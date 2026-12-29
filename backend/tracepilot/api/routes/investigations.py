import uuid

from fastapi import APIRouter

from tracepilot.api import schemas, views
from tracepilot.api.deps import PrincipalDep, SessionDep, SettingsDep
from tracepilot.auth import Permission
from tracepilot.investigation import lifecycle
from tracepilot.patching import workflow
from tracepilot.services import access

router = APIRouter(prefix="/investigations", tags=["investigations"])


@router.get("/{investigation_id}")
def get_investigation(
    investigation_id: uuid.UUID, session: SessionDep, who: PrincipalDep
) -> schemas.InvestigationDetail:
    """The full trace: timeline, evidence, tool executions, model calls and findings."""
    return views.investigation(access.investigation(session, who, investigation_id))


@router.post("/{investigation_id}/cancel")
def cancel_investigation(
    investigation_id: uuid.UUID, session: SessionDep, who: PrincipalDep
) -> schemas.InvestigationSummary:
    row = access.investigation(session, who, investigation_id, Permission.INVESTIGATE)
    lifecycle.cancel(session, row, f"user:{who.name}")
    return schemas.InvestigationSummary.model_validate(row)


@router.post("/{investigation_id}/patches", status_code=202)
def request_patch(
    investigation_id: uuid.UUID, session: SessionDep, who: PrincipalDep, settings: SettingsDep
) -> schemas.PatchDetail:
    row = access.investigation(session, who, investigation_id, Permission.PROPOSE_PATCH)
    return views.patch(session, workflow.request_patch(session, who, row), who, settings)
