"""Creates investigations and changes their status. The only module that writes the status."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tracepilot.config import Settings
from tracepilot.enums import FailureCategory, InvestigationStatus, JobKind
from tracepilot.errors import Conflict
from tracepilot.jobs import queue
from tracepilot.models import Incident, Investigation, InvestigationEvent
from tracepilot.providers.base import ModelProvider
from tracepilot.providers.prompts import PROMPT_VERSION
from tracepilot.services import audit
from tracepilot.states import ACTIVE_INVESTIGATION, check_transition, is_terminal
from tracepilot.tools.registry import ToolPermission

LIMITS = (
    "max_model_calls",
    "max_tool_calls",
    "max_total_tokens",
    "max_output_tokens",
    "max_cost_usd",
    "max_invalid_outputs",
    "max_failed_tool_turns",
    "investigation_deadline_seconds",
    "max_evidence_chars",
)


def add_event(
    session: Session,
    investigation_id: uuid.UUID,
    type_: str,
    message: str,
    from_status: str | None = None,
    to_status: str | None = None,
) -> None:
    last = session.scalar(
        select(func.max(InvestigationEvent.seq)).where(
            InvestigationEvent.investigation_id == investigation_id
        )
    )
    session.add(
        InvestigationEvent(
            investigation_id=investigation_id,
            seq=(last or 0) + 1,
            type=type_,
            message=message,
            from_status=from_status,
            to_status=to_status,
        )
    )
    session.flush()


def lock(session: Session, investigation_id: uuid.UUID) -> Investigation:
    return session.execute(
        select(Investigation).where(Investigation.id == investigation_id).with_for_update()
    ).scalar_one()


def transition(
    session: Session, investigation: Investigation, target: InvestigationStatus, message: str
) -> None:
    """The caller must hold the row lock from `lock`."""
    current = investigation.status
    check_transition(current, target)
    investigation.status = target
    if is_terminal(target):
        investigation.finished_at = datetime.now(UTC)
    add_event(session, investigation.id, "status_changed", message, current, target)


def fail(
    session: Session, investigation: Investigation, category: FailureCategory, detail: str
) -> None:
    timed_out = category is FailureCategory.DEADLINE_EXCEEDED
    status = InvestigationStatus.TIMED_OUT if timed_out else InvestigationStatus.FAILED
    investigation.failure_category = category
    investigation.failure_detail = detail
    transition(session, investigation, status, f"{category}: {detail}")
    audit.record(
        session,
        investigation.incident.project_id,
        "worker",
        f"investigation.{status}",
        "investigation",
        investigation.id,
        category=category,
    )


def start(
    session: Session,
    incident: Incident,
    requested_by: uuid.UUID,
    actor: str,
    provider: ModelProvider,
    settings: Settings,
) -> Investigation:
    # Serializes starts per incident, so the checks below cannot race.
    session.execute(select(Incident.id).where(Incident.id == incident.id).with_for_update())
    active = select(Investigation).where(Investigation.status.in_(ACTIVE_INVESTIGATION))
    if session.scalar(active.where(Investigation.incident_id == incident.id)):
        raise Conflict("this incident already has an active investigation", "already_active")
    in_project = session.scalar(
        select(func.count()).select_from(
            active.join(Incident).where(Incident.project_id == incident.project_id).subquery()
        )
    )
    if (in_project or 0) >= settings.max_active_investigations_per_project:
        raise Conflict("too many active investigations in this project", "concurrency_limit")
    investigation = Investigation(
        incident_id=incident.id,
        requested_by=requested_by,
        provider=provider.name,
        model=provider.model,
        prompt_version=PROMPT_VERSION,
        limits={name: getattr(settings, name) for name in LIMITS},
        tool_permissions=[p.value for p in ToolPermission],
    )
    session.add(investigation)
    session.flush()
    add_event(
        session,
        investigation.id,
        "created",
        f"Requested by {actor} using {provider.name}/{provider.model}",
        to_status=InvestigationStatus.RECEIVED,
    )
    queue.enqueue(session, JobKind.INVESTIGATION, investigation.id)
    audit.record(
        session,
        incident.project_id,
        actor,
        "investigation.started",
        "investigation",
        investigation.id,
        provider=provider.name,
        model=provider.model,
    )
    return investigation


def cancel(session: Session, investigation: Investigation, actor: str) -> None:
    locked = lock(session, investigation.id)
    session.refresh(locked)
    transition(session, locked, InvestigationStatus.CANCELLED, f"Cancelled by {actor}")
    audit.record(
        session,
        locked.incident.project_id,
        actor,
        "investigation.cancelled",
        "investigation",
        locked.id,
    )
