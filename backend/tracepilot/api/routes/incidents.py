import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload, selectinload

from tracepilot.api import schemas, views
from tracepilot.api.deps import LimitDep, OffsetDep, PrincipalDep, SessionDep, SettingsDep
from tracepilot.auth import Permission
from tracepilot.enums import IncidentStatus, Severity
from tracepilot.investigation import lifecycle
from tracepilot.models import Incident, Project, Service
from tracepilot.providers.factory import build_provider
from tracepilot.services import access, incidents

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("", status_code=201, responses={200: {"description": "Already ingested"}})
def create_incident(
    body: schemas.IncidentCreate, session: SessionDep, who: PrincipalDep, response: Response
) -> schemas.IncidentOut:
    incident, created = incidents.create(session, who, body)
    if not created:
        response.status_code = 200
    return views.incident(incident)


@router.get("")
def list_incidents(
    session: SessionDep,
    who: PrincipalDep,
    search: Annotated[str, Query(max_length=200, pattern=r"^[^\x00]*$")] = "",
    severity: Severity | None = None,
    status: IncidentStatus | None = None,
    service: Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00]*$")] = None,
    limit: LimitDep = 25,
    offset: OffsetDep = 0,
) -> schemas.Page[schemas.IncidentOut]:
    query = (
        select(Incident)
        .join(Project)
        .where(Incident.project_id.in_(who.project_ids), Project.is_evaluation.is_(False))
    )
    if search:
        query = query.where(
            or_(
                Incident.title.icontains(search, autoescape=True),
                Incident.description.icontains(search, autoescape=True),
            )
        )
    if severity:
        query = query.where(Incident.severity == severity)
    if status:
        query = query.where(Incident.status == status)
    if service:
        query = query.join(Service).where(Service.name == service)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.options(
            joinedload(Incident.project),
            joinedload(Incident.service),
            selectinload(Incident.investigations),
        )
        .order_by(Incident.created_at.desc(), Incident.id)
        .limit(limit)
        .offset(offset)
    )
    return schemas.Page(
        items=[views.incident(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.get("/{incident_id}")
def get_incident(
    incident_id: uuid.UUID, session: SessionDep, who: PrincipalDep
) -> schemas.IncidentDetail:
    row = access.incident(session, who, incident_id)
    return schemas.IncidentDetail(
        **views.incident(row).model_dump(),
        investigations=[schemas.InvestigationSummary.model_validate(i) for i in row.investigations],
    )


@router.patch("/{incident_id}")
def update_incident(
    incident_id: uuid.UUID, body: schemas.IncidentUpdate, session: SessionDep, who: PrincipalDep
) -> schemas.IncidentOut:
    row = access.incident(session, who, incident_id, Permission.MANAGE_INCIDENTS)
    incidents.set_status(session, who, row, body.status)
    return views.incident(row)


@router.post("/{incident_id}/investigations", status_code=202)
def start_investigation(
    incident_id: uuid.UUID,
    body: schemas.InvestigationCreate,
    session: SessionDep,
    who: PrincipalDep,
    settings: SettingsDep,
) -> schemas.InvestigationSummary:
    incident = access.incident(session, who, incident_id, Permission.INVESTIGATE)
    provider = build_provider(body.provider or settings.provider, settings)
    row = lifecycle.start(session, incident, who.user_id, f"user:{who.name}", provider, settings)
    return schemas.InvestigationSummary.model_validate(row)
