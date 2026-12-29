from fastapi import APIRouter
from sqlalchemy import func, select

from tracepilot.api import schemas, views
from tracepilot.api.deps import PrincipalDep, SessionDep, SettingsDep
from tracepilot.demo import scenarios
from tracepilot.enums import ApprovalStatus, IncidentStatus
from tracepilot.errors import NotFound
from tracepilot.investigation.lifecycle import LIMITS
from tracepilot.models import (
    ApprovalRequest,
    AuditEvent,
    Incident,
    Investigation,
    PatchProposal,
    Project,
)
from tracepilot.providers.factory import anthropic_configured
from tracepilot.states import ACTIVE_INVESTIGATION, is_terminal

router = APIRouter()


@router.get("/me", tags=["session"])
def me(session: SessionDep, who: PrincipalDep) -> schemas.MeOut:
    projects = session.scalars(select(Project).where(Project.id.in_(who.project_ids)))
    return schemas.MeOut(
        id=who.user_id,
        name=who.name,
        memberships=[
            schemas.MembershipOut(
                project_id=p.id,
                project=p.slug,
                role=who.roles[p.id],
                is_evaluation=p.is_evaluation,
            )
            for p in projects
        ],
    )


@router.get("/dashboard", tags=["dashboard"])
def dashboard(session: SessionDep, who: PrincipalDep) -> schemas.DashboardOut:
    projects = list(
        session.scalars(
            select(Project.id).where(
                Project.id.in_(who.project_ids), Project.is_evaluation.is_(False)
            )
        )
    )
    counts = session.execute(
        select(Investigation.status, func.count())
        .join(Incident)
        .where(Incident.project_id.in_(projects))
        .group_by(Investigation.status)
    )
    by_status = {status: count for status, count in counts}
    recent = session.scalars(
        select(Incident)
        .where(Incident.project_id.in_(projects))
        .order_by(Incident.created_at.desc())
        .limit(5)
    )
    activity = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.project_id.in_(projects))
        .order_by(AuditEvent.created_at.desc())
        .limit(12)
    )
    return schemas.DashboardOut(
        incidents_open=session.scalar(
            select(func.count(Incident.id)).where(
                Incident.project_id.in_(projects), Incident.status != IncidentStatus.RESOLVED
            )
        )
        or 0,
        investigations_active=sum(by_status.get(s, 0) for s in ACTIVE_INVESTIGATION),
        approvals_pending=session.scalar(
            select(func.count(ApprovalRequest.id))
            .join(PatchProposal)
            .join(Investigation, PatchProposal.investigation_id == Investigation.id)
            .join(Incident)
            .where(
                Incident.project_id.in_(projects),
                ApprovalRequest.status == ApprovalStatus.PENDING,
            )
        )
        or 0,
        investigations_finished={s: n for s, n in by_status.items() if is_terminal(s)},
        recent_incidents=[views.incident(r) for r in recent],
        recent_activity=[schemas.AuditOut.model_validate(a) for a in activity],
    )


@router.get("/settings", tags=["settings"])
def read_settings(_: PrincipalDep, settings: SettingsDep) -> schemas.SettingsOut:
    """Effective configuration. Credentials are reported only as configured or not."""
    return schemas.SettingsOut(
        demo_mode=settings.demo_mode,
        providers=[
            schemas.ProviderOut(
                name="deterministic",
                model="rules-v1",
                configured=True,
                is_default=settings.provider == "deterministic",
                is_ai=False,
            ),
            schemas.ProviderOut(
                name="anthropic",
                model=settings.anthropic_model,
                configured=anthropic_configured(settings),
                is_default=settings.provider == "anthropic",
                is_ai=True,
            ),
            schemas.ProviderOut(
                name="ollama",
                model=settings.ollama_model,
                configured=settings.ollama_model is not None,
                is_default=settings.provider == "ollama",
                is_ai=True,
            ),
        ],
        validation_mode=settings.validation_mode,
        cost_tracking=settings.pricing() is not None,
        limits={name: getattr(settings, name) for name in LIMITS},
    )


@router.get("/demo/scenarios", tags=["demo"])
def list_scenarios(_: PrincipalDep, settings: SettingsDep) -> list[schemas.ScenarioOut]:
    if not settings.demo_mode:
        return []
    return [
        schemas.ScenarioOut(id=s.id, title=s.title, description=s.description)
        for s in scenarios.SCENARIOS.values()
    ]


@router.post("/demo/scenarios/{scenario_id}/trigger", status_code=201, tags=["demo"])
def trigger_scenario(
    scenario_id: str, session: SessionDep, who: PrincipalDep, settings: SettingsDep
) -> schemas.IncidentOut:
    """Send real traffic to the synthetic FreightFlow app and report the result as an incident."""
    scenario = scenarios.SCENARIOS.get(scenario_id)
    if not settings.demo_mode or scenario is None:
        raise NotFound("scenario not found")
    return views.incident(scenarios.trigger(session, who, scenario, settings))
