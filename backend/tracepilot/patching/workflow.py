"""User-facing patch operations: request, validate, ask for approval, decide."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot.auth import Permission, Principal
from tracepilot.config import Settings
from tracepilot.enums import (
    ApprovalStatus,
    InvestigationStatus,
    JobKind,
    PatchStatus,
    ValidationStatus,
)
from tracepilot.errors import AppError, Conflict, Forbidden
from tracepilot.investigation import lifecycle
from tracepilot.jobs import queue
from tracepilot.models import ApprovalRequest, Investigation, PatchProposal, ValidationRun
from tracepilot.providers.prompts import PROMPT_VERSION
from tracepilot.services import access, audit
from tracepilot.states import check_transition


def request_patch(session: Session, who: Principal, investigation: Investigation) -> PatchProposal:
    lifecycle.lock(session, investigation.id)
    if investigation.status is not InvestigationStatus.HYPOTHESIS_FORMED:
        raise Conflict("a patch needs an investigation that ended with a hypothesis")
    if investigation.outcome != "likely_root_cause":
        raise Conflict("competing hypotheses must be resolved before a patch is prepared")
    if investigation.incident.snapshot is not None:
        raise Conflict("evaluation snapshots cannot be patched")
    in_generation = (PatchStatus.QUEUED, PatchStatus.GENERATING)
    if any(p.status in in_generation for p in investigation.patches):
        raise Conflict("a patch is already being prepared", "already_active")
    patch = PatchProposal(
        investigation_id=investigation.id,
        requested_by=who.user_id,
        provider=investigation.provider,
        model=investigation.model,
        prompt_version=PROMPT_VERSION,
    )
    session.add(patch)
    session.flush()
    queue.enqueue(session, JobKind.PATCH_GENERATION, patch.id)
    _audit(session, patch, who, "patch.requested")
    return patch


def request_validation(
    session: Session, who: Principal, patch: PatchProposal, settings: Settings
) -> ValidationRun:
    if settings.validation_mode == "review_only":
        raise Conflict(
            "executing generated code is disabled here (review-only mode)", "validation_disabled"
        )
    if patch.status is not PatchStatus.PROPOSED or patch.content_sha256 is None:
        raise Conflict(f"a patch that is {patch.status} cannot be validated")
    if any(
        v.status in (ValidationStatus.QUEUED, ValidationStatus.RUNNING) for v in patch.validations
    ):
        raise Conflict("a validation is already running", "already_active")
    run = ValidationRun(
        patch_id=patch.id, requested_by=who.user_id, patch_sha256=patch.content_sha256
    )
    session.add(run)
    session.flush()
    queue.enqueue(session, JobKind.VALIDATION, run.id)
    _audit(session, patch, who, "validation.requested", validation_id=str(run.id))
    return run


def request_approval(session: Session, who: Principal, patch: PatchProposal) -> ApprovalRequest:
    check_transition(patch.status, PatchStatus.AWAITING_REVIEW)
    assert patch.content_sha256 is not None
    latest = patch.validations[0] if patch.validations else None
    if latest and latest.status is not ValidationStatus.PASSED:
        raise Conflict(
            f"the latest validation is {latest.status}; only a passing patch, or one that was"
            " never executed, can be sent for review",
            "validation_not_passed",
        )
    patch.status = PatchStatus.AWAITING_REVIEW
    approval = ApprovalRequest(
        patch_id=patch.id,
        patch_sha256=patch.content_sha256,
        validation_id=latest.id if latest else None,
        requested_by=who.user_id,
    )
    session.add(approval)
    session.flush()
    _audit(session, patch, who, "approval.requested", validated=latest is not None)
    return approval


def decide(
    session: Session,
    who: Principal,
    approval_id: uuid.UUID,
    *,
    approve: bool,
    reason: str,
    acknowledge_unvalidated: bool,
) -> ApprovalRequest:
    visible = access.approval(session, who, approval_id)
    patch = access.patch(session, who, visible.patch_id, Permission.DECIDE_APPROVAL)
    approval = session.execute(
        select(ApprovalRequest)
        .where(ApprovalRequest.id == approval_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()
    target = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
    check_transition(approval.status, target)
    if approval.requested_by == who.user_id:
        raise Forbidden("you cannot decide on your own request", "self_approval")
    if not approve and not reason.strip():
        raise AppError("a reason is required to reject", "reason_required")
    if approve and approval.validation_id is None and not acknowledge_unvalidated:
        raise Conflict(
            "this patch was never executed; acknowledge that explicitly to approve it",
            "unvalidated_not_acknowledged",
        )
    if approval.patch_sha256 != patch.content_sha256:
        raise Conflict("the patch changed after review was requested", "patch_changed")
    target_patch = PatchStatus.APPROVED if approve else PatchStatus.REJECTED
    check_transition(patch.status, target_patch)
    patch.status = target_patch
    approval.status = target
    approval.decided_by = who.user_id
    approval.decided_at = datetime.now(UTC)
    approval.reason = reason.strip() or None
    approval.acknowledged_unvalidated = approve and approval.validation_id is None
    _audit(
        session,
        patch,
        who,
        f"approval.{target}",
        sha256=patch.content_sha256,
        validated=approval.validation_id is not None,
        reason=approval.reason,
    )
    return approval


def _audit(
    session: Session, patch: PatchProposal, who: Principal, action: str, **data: object
) -> None:
    project_id = patch.investigation.incident.project_id
    audit.record(session, project_id, f"user:{who.name}", action, "patch", patch.id, **data)
