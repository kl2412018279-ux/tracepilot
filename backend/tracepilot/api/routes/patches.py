import uuid

from fastapi import APIRouter
from sqlalchemy import case, select

from tracepilot.api import schemas, views
from tracepilot.api.deps import LimitDep, PrincipalDep, SessionDep, SettingsDep
from tracepilot.auth import Permission
from tracepilot.enums import ApprovalStatus
from tracepilot.models import (
    ApprovalRequest,
    AuditEvent,
    Incident,
    Investigation,
    PatchProposal,
)
from tracepilot.patching import workflow
from tracepilot.services import access

router = APIRouter()


@router.get("/patches/{patch_id}", tags=["patches"])
def get_patch(
    patch_id: uuid.UUID, session: SessionDep, who: PrincipalDep, settings: SettingsDep
) -> schemas.PatchDetail:
    return views.patch(session, access.patch(session, who, patch_id), who, settings)


@router.post("/patches/{patch_id}/validations", status_code=202, tags=["patches"])
def validate_patch(
    patch_id: uuid.UUID, session: SessionDep, who: PrincipalDep, settings: SettingsDep
) -> schemas.ValidationOut:
    row = access.patch(session, who, patch_id, Permission.PROPOSE_PATCH)
    run = workflow.request_validation(session, who, row, settings)
    return schemas.ValidationOut.model_validate(run)


@router.post("/patches/{patch_id}/approval-requests", status_code=201, tags=["approvals"])
def request_approval(
    patch_id: uuid.UUID, session: SessionDep, who: PrincipalDep
) -> schemas.ApprovalOut:
    row = access.patch(session, who, patch_id, Permission.PROPOSE_PATCH)
    return views.approval(workflow.request_approval(session, who, row), who)


@router.get("/approvals", tags=["approvals"])
def list_approvals(
    session: SessionDep, who: PrincipalDep, limit: LimitDep = 50
) -> list[schemas.ApprovalOut]:
    rows = session.scalars(
        select(ApprovalRequest)
        .join(PatchProposal)
        .join(Investigation, PatchProposal.investigation_id == Investigation.id)
        .join(Incident)
        .where(Incident.project_id.in_(who.project_ids))
        .order_by(
            case((ApprovalRequest.status == ApprovalStatus.PENDING, 0), else_=1),
            ApprovalRequest.created_at.desc(),
        )
        .limit(limit)
    )
    return [views.approval(r, who) for r in rows]


@router.post("/approvals/{approval_id}/decision", tags=["approvals"])
def decide(
    approval_id: uuid.UUID,
    body: schemas.ApprovalDecision,
    session: SessionDep,
    who: PrincipalDep,
) -> schemas.ApprovalOut:
    row = workflow.decide(
        session,
        who,
        approval_id,
        approve=body.decision == "approve",
        reason=body.reason,
        acknowledge_unvalidated=body.acknowledge_unvalidated,
    )
    session.flush()
    session.refresh(row)
    return views.approval(row, who)


@router.get("/audit-events", tags=["audit"])
def list_audit_events(
    session: SessionDep,
    who: PrincipalDep,
    subject_id: uuid.UUID | None = None,
    limit: LimitDep = 50,
) -> list[schemas.AuditOut]:
    query = select(AuditEvent).where(AuditEvent.project_id.in_(who.project_ids))
    if subject_id:
        query = query.where(AuditEvent.subject_id == subject_id)
    rows = session.scalars(query.order_by(AuditEvent.created_at.desc()).limit(limit))
    return [schemas.AuditOut.model_validate(r) for r in rows]
