"""Explicit state machines. Every status change in the system goes through `check_transition`."""

from collections.abc import Mapping
from enum import StrEnum

from tracepilot.enums import (
    ApprovalStatus,
    IncidentStatus,
    InvestigationStatus,
    PatchStatus,
    ValidationStatus,
)
from tracepilot.errors import Conflict

_I = InvestigationStatus
_P = PatchStatus
_V = ValidationStatus
_STOPPED = frozenset({_I.FAILED, _I.TIMED_OUT, _I.CANCELLED})

TRANSITIONS: Mapping[type[StrEnum], Mapping[StrEnum, frozenset[StrEnum]]] = {
    InvestigationStatus: {
        _I.RECEIVED: frozenset({_I.COLLECTING_EVIDENCE}) | _STOPPED,
        _I.COLLECTING_EVIDENCE: frozenset({_I.ANALYZING}) | _STOPPED,
        _I.ANALYZING: frozenset(
            {_I.COLLECTING_EVIDENCE, _I.HYPOTHESIS_FORMED, _I.INSUFFICIENT_EVIDENCE}
        )
        | _STOPPED,
    },
    PatchStatus: {
        _P.QUEUED: frozenset({_P.GENERATING, _P.GENERATION_FAILED}),
        _P.GENERATING: frozenset({_P.PROPOSED, _P.DECLINED, _P.GENERATION_FAILED}),
        _P.PROPOSED: frozenset({_P.AWAITING_REVIEW}),
        _P.AWAITING_REVIEW: frozenset({_P.APPROVED, _P.REJECTED}),
    },
    ValidationStatus: {
        _V.QUEUED: frozenset({_V.RUNNING, _V.ERROR}),
        _V.RUNNING: frozenset({_V.PASSED, _V.FAILED, _V.ERROR}),
    },
    ApprovalStatus: {
        ApprovalStatus.PENDING: frozenset({ApprovalStatus.APPROVED, ApprovalStatus.REJECTED}),
    },
    IncidentStatus: {
        IncidentStatus.OPEN: frozenset({IncidentStatus.ACKNOWLEDGED, IncidentStatus.RESOLVED}),
        IncidentStatus.ACKNOWLEDGED: frozenset({IncidentStatus.RESOLVED, IncidentStatus.OPEN}),
        IncidentStatus.RESOLVED: frozenset({IncidentStatus.OPEN}),
    },
}


class InvalidTransition(Conflict):
    code = "invalid_transition"


def is_terminal(status: StrEnum) -> bool:
    return not TRANSITIONS[type(status)].get(status)


def check_transition(current: StrEnum, target: StrEnum) -> None:
    if target not in TRANSITIONS[type(current)].get(current, frozenset()):
        raise InvalidTransition(f"cannot move {type(current).__name__} from {current} to {target}")


ACTIVE_INVESTIGATION = tuple(s for s in InvestigationStatus if not is_terminal(s))
