"""Builds responses that combine several rows."""

from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot.api import schemas
from tracepilot.auth import Principal
from tracepilot.config import Settings
from tracepilot.enums import ApprovalStatus, ModelCallStatus, ValidationStatus
from tracepilot.models import ApprovalRequest, Incident, Investigation, ModelCall, PatchProposal


def incident(row: Incident) -> schemas.IncidentOut:
    latest = row.investigations[0] if row.investigations else None
    return schemas.IncidentOut(
        id=row.id,
        project_id=row.project_id,
        project=row.project.slug,
        service=row.service.name,
        external_id=row.external_id,
        title=row.title,
        description=row.description,
        severity=row.severity,
        status=row.status,
        is_synthetic=row.is_synthetic,
        window_start=row.window_start,
        window_end=row.window_end,
        created_at=row.created_at,
        latest_investigation=(
            schemas.InvestigationSummary.model_validate(latest) if latest else None
        ),
    )


def _sum(values: Iterable[float | None]) -> float | None:
    reported = [v for v in values if v is not None]
    return sum(reported) if reported else None


def usage(calls: Sequence[ModelCall]) -> schemas.UsageOut:
    tokens_in = _sum(c.input_tokens for c in calls)
    tokens_out = _sum(c.output_tokens for c in calls)
    return schemas.UsageOut(
        calls=len(calls),
        failed_calls=sum(
            c.status in (ModelCallStatus.ERROR, ModelCallStatus.INVALID_OUTPUT) for c in calls
        ),
        input_tokens=None if tokens_in is None else int(tokens_in),
        output_tokens=None if tokens_out is None else int(tokens_out),
        cost_usd=_sum(c.cost_usd for c in calls),
        latency_ms=sum(c.latency_ms or 0 for c in calls),
    )


def investigation(row: Investigation) -> schemas.InvestigationDetail:
    summary = schemas.InvestigationSummary.model_validate(row)
    return schemas.InvestigationDetail(
        **summary.model_dump(),
        incident=incident(row.incident),
        prompt_version=row.prompt_version,
        limits=row.limits,
        tool_permissions=row.tool_permissions,
        deadline_at=row.deadline_at,
        failure_detail=row.failure_detail,
        summary=row.summary,
        missing_information=row.missing_information,
        recommended_next_steps=row.recommended_next_steps,
        events=[schemas.EventOut.model_validate(e) for e in row.events],
        evidence=[schemas.EvidenceOut.model_validate(e) for e in row.evidence],
        tool_executions=[schemas.ToolExecutionOut.model_validate(t) for t in row.tool_executions],
        hypotheses=[schemas.HypothesisOut.model_validate(h) for h in row.hypotheses],
        model_calls=[schemas.ModelCallOut.model_validate(c) for c in row.model_calls],
        usage=usage(row.model_calls),
        patches=[schemas.PatchSummary.model_validate(p) for p in row.patches],
    )


def approval(row: ApprovalRequest, who: Principal) -> schemas.ApprovalOut:
    return schemas.ApprovalOut(
        id=row.id,
        patch_id=row.patch_id,
        incident_title=row.patch.investigation.incident.title,
        patch_summary=row.patch.summary,
        status=row.status,
        validated=row.validation_id is not None,
        requested_by=row.requester.name,
        requested_at=row.created_at,
        decided_by=row.decider.name if row.decider else None,
        decided_at=row.decided_at,
        reason=row.reason,
        acknowledged_unvalidated=row.acknowledged_unvalidated,
        requested_by_me=row.requested_by == who.user_id,
    )


def patch(
    session: Session, row: PatchProposal, who: Principal, settings: Settings
) -> schemas.PatchDetail:
    calls = session.scalars(select(ModelCall).where(ModelCall.patch_id == row.id)).all()
    latest = row.validations[0] if row.validations else None
    facts = schemas.PatchFacts(
        generated=row.content_sha256 is not None,
        applied_in_sandbox=any(v.patch_applied for v in row.validations),
        tests_executed=any(v.test_runs for v in row.validations),
        tests_passed=latest is not None and latest.status is ValidationStatus.PASSED,
        human_approved=any(a.status is ApprovalStatus.APPROVED for a in row.approvals),
    )
    return schemas.PatchDetail(
        id=row.id,
        investigation_id=row.investigation_id,
        incident_title=row.investigation.incident.title,
        status=row.status,
        provider=row.provider,
        model=row.model,
        prompt_version=row.prompt_version,
        summary=row.summary,
        rationale=row.rationale,
        limitations=row.limitations,
        expected_failure=row.expected_failure,
        content_sha256=row.content_sha256,
        failure_detail=row.failure_detail,
        created_at=row.created_at,
        validation_mode=settings.validation_mode,
        facts=facts,
        files=[schemas.PatchFileOut.model_validate(f) for f in row.files],
        validations=[schemas.ValidationOut.model_validate(v) for v in row.validations],
        approvals=[approval(a, who) for a in row.approvals],
        usage=usage(calls),
    )
