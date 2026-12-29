"""Creates the synthetic demo users and projects. Idempotent; refuses to run outside demo mode."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.auth import hash_token
from tracepilot.config import Settings, get_settings
from tracepilot.enums import Role
from tracepilot.models import Membership, Project, Service, User

DEMO_PROJECT = "freightflow"
EVALUATION_PROJECT = "evaluations"


def seed(session: Session, settings: Settings) -> None:
    projects = [
        ensure_project(session, DEMO_PROJECT, "FreightFlow (synthetic demo)", evaluation=False),
        ensure_project(session, EVALUATION_PROJECT, "Evaluation runs", evaluation=True),
    ]
    for name in ("shipment-api", "payment-gateway"):
        if not session.scalar(
            select(Service).where(Service.project_id == projects[0].id, Service.name == name)
        ):
            session.add(Service(project_id=projects[0].id, name=name))
    for name, token, role in (
        ("Dana (demo responder)", settings.demo_responder_token, Role.RESPONDER),
        ("Riley (demo reviewer)", settings.demo_reviewer_token, Role.REVIEWER),
        ("Vic (demo viewer)", settings.demo_viewer_token, Role.VIEWER),
    ):
        user = session.scalar(select(User).where(User.name == name))
        if user is None:
            user = User(name=name)
            session.add(user)
        user.token_hash = hash_token(token.get_secret_value())
        session.flush()
        for project in projects:
            if not session.scalar(
                select(Membership).where(
                    Membership.user_id == user.id, Membership.project_id == project.id
                )
            ):
                session.add(Membership(user_id=user.id, project_id=project.id, role=role))


def ensure_project(session: Session, slug: str, name: str, *, evaluation: bool) -> Project:
    project = session.scalar(select(Project).where(Project.slug == slug))
    if project is None:
        project = Project(slug=slug, name=name, is_synthetic=True, is_evaluation=evaluation)
        session.add(project)
        session.flush()
    return project


if __name__ == "__main__":
    current = get_settings()
    if not current.demo_mode:
        raise SystemExit("TRACEPILOT_DEMO_MODE is not enabled; nothing was seeded")
    with db.transaction() as s:
        seed(s, current)
    print("Seeded synthetic demo users and projects")
