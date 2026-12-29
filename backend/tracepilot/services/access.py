"""Loads resources through project membership. API routes must not query by id in any other way."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot.auth import Permission, Principal
from tracepilot.errors import NotFound
from tracepilot.models import ApprovalRequest, Incident, Investigation, PatchProposal

READ = Permission.READ


def incident(
    session: Session, who: Principal, incident_id: uuid.UUID, permission: Permission = READ
) -> Incident:
    found = session.get(Incident, incident_id)
    if found is None:
        raise NotFound("resource not found")
    who.require(found.project_id, permission)
    return found


def investigation(
    session: Session, who: Principal, investigation_id: uuid.UUID, permission: Permission = READ
) -> Investigation:
    found = session.get(Investigation, investigation_id)
    if found is None:
        raise NotFound("resource not found")
    who.require(found.incident.project_id, permission)
    return found


def patch(
    session: Session, who: Principal, patch_id: uuid.UUID, permission: Permission = READ
) -> PatchProposal:
    """Returns the patch with its row locked, unless it is only being read."""
    query = select(PatchProposal).where(PatchProposal.id == patch_id)
    if permission is not READ:
        query = query.with_for_update()
    found = session.scalar(query)
    if found is None:
        raise NotFound("resource not found")
    who.require(found.investigation.incident.project_id, permission)
    return found


def approval(session: Session, who: Principal, approval_id: uuid.UUID) -> ApprovalRequest:
    found = session.get(ApprovalRequest, approval_id)
    if found is None:
        raise NotFound("resource not found")
    who.require(found.patch.investigation.incident.project_id, READ)
    return found
