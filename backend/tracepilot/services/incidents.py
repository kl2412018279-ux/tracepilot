from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tracepilot.api.schemas import IncidentCreate
from tracepilot.auth import Permission, Principal
from tracepilot.enums import IncidentStatus
from tracepilot.errors import AppError, Conflict, NotFound
from tracepilot.models import Incident, Project, Service
from tracepilot.services import audit
from tracepilot.states import check_transition

# The fields that make a repeated delivery "the same incident".
_IDENTITY = ("service_id", "title", "description", "severity", "window_start", "window_end")


def create(session: Session, who: Principal, body: IncidentCreate) -> tuple[Incident, bool]:
    """Idempotent on (project, external_id). Returns the incident and whether it is new."""
    project = session.scalar(select(Project).where(Project.slug == body.project))
    if project is None:
        raise NotFound("project not found")
    who.require(project.id, Permission.MANAGE_INCIDENTS)
    service = session.scalar(
        select(Service).where(Service.project_id == project.id, Service.name == body.service)
    )
    if service is None:
        raise AppError(f"unknown service '{body.service}'", "unknown_service")
    values = {
        "service_id": service.id,
        **body.model_dump(exclude={"project", "service"}),
    }
    # ON CONFLICT makes concurrent deliveries of one alert safe without a check-then-insert race.
    new_id = session.scalar(
        insert(Incident)
        .values(project_id=project.id, is_synthetic=project.is_synthetic, **values)
        .on_conflict_do_nothing(index_elements=["project_id", "external_id"])
        .returning(Incident.id)
    )
    if new_id is None:
        existing = session.scalars(
            select(Incident).where(
                Incident.project_id == project.id, Incident.external_id == body.external_id
            )
        ).one()
        if any(getattr(existing, name) != values[name] for name in _IDENTITY):
            raise Conflict(
                "external_id was already used for a different incident", "external_id_reused"
            )
        return existing, False
    incident = session.get_one(Incident, new_id)
    audit.record(
        session, project.id, f"user:{who.name}", "incident.created", "incident", incident.id
    )
    return incident, True


def set_status(
    session: Session, who: Principal, incident: Incident, status: IncidentStatus
) -> None:
    session.refresh(incident, with_for_update=True)
    check_transition(incident.status, status)
    previous, incident.status = incident.status, status
    audit.record(
        session,
        incident.project_id,
        f"user:{who.name}",
        "incident.status_changed",
        "incident",
        incident.id,
        previous=previous,
        status=status,
    )
