import uuid
from typing import Any

from sqlalchemy.orm import Session

from tracepilot.models import AuditEvent


def record(
    session: Session,
    project_id: uuid.UUID,
    actor: str,
    action: str,
    subject_type: str,
    subject_id: uuid.UUID,
    **data: Any,
) -> None:
    session.add(
        AuditEvent(
            project_id=project_id,
            actor=actor,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            data=data,
        )
    )
