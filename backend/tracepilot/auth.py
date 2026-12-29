"""Bearer-token authentication and project-scoped role permissions."""

import hashlib
import uuid
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot.enums import Role
from tracepilot.errors import Forbidden, NotFound, Unauthenticated
from tracepilot.models import Membership, User


class Permission(StrEnum):
    READ = "read"
    MANAGE_INCIDENTS = "manage_incidents"
    INVESTIGATE = "investigate"
    PROPOSE_PATCH = "propose_patch"
    DECIDE_APPROVAL = "decide_approval"


_RESPONDER = {
    Permission.READ,
    Permission.MANAGE_INCIDENTS,
    Permission.INVESTIGATE,
    Permission.PROPOSE_PATCH,
}
ROLE_PERMISSIONS: dict[Role, set[Permission]] = {
    Role.VIEWER: {Permission.READ},
    Role.RESPONDER: _RESPONDER,
    Role.REVIEWER: _RESPONDER | {Permission.DECIDE_APPROVAL},
}


def hash_token(token: str) -> str:
    """Tokens are high-entropy random strings, so a plain SHA-256 is sufficient."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    name: str
    roles: dict[uuid.UUID, Role]

    @property
    def project_ids(self) -> list[uuid.UUID]:
        return list(self.roles)

    def require(self, project_id: uuid.UUID, permission: Permission) -> None:
        """Non-members get 404 so that other projects' resources are not discoverable."""
        role = self.roles.get(project_id)
        if role is None:
            raise NotFound("resource not found")
        if permission not in ROLE_PERMISSIONS[role]:
            raise Forbidden(f"role '{role}' may not {permission.value.replace('_', ' ')}")


def authenticate(session: Session, authorization: str | None) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthenticated("a bearer token is required")
    user = session.scalar(select(User).where(User.token_hash == hash_token(token)))
    if user is None:
        raise Unauthenticated("invalid token")
    memberships = session.scalars(select(Membership).where(Membership.user_id == user.id))
    return Principal(user.id, user.name, {m.project_id: m.role for m in memberships})
