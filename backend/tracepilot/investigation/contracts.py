"""Typed outputs a model must produce. Everything here is validated before it is stored."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RootCauseCategory(StrEnum):
    MISSING_TIMEOUT = "missing_timeout"
    DUPLICATE_PROCESSING = "duplicate_processing"
    CONNECTION_EXHAUSTION = "connection_exhaustion"
    RETRY_AMPLIFICATION = "retry_amplification"
    INVALID_STATE_TRANSITION = "invalid_state_transition"
    STALE_CACHE = "stale_cache"
    WORKER_FAILURE = "worker_failure"
    INCORRECT_VALIDATION = "incorrect_validation"
    OTHER = "other"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Observation(Contract):
    evidence_id: str = Field(description="Reference of collected evidence, such as E3")
    quote: str = Field(
        min_length=8, max_length=500, description="Text copied verbatim from that evidence"
    )
    interpretation: str = Field(max_length=600, description="What it implies; this is inference")


class CodeLocation(Contract):
    evidence_id: str = Field(description="Evidence from read_source_file covering these lines")
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class HypothesisDraft(Contract):
    title: str = Field(min_length=5, max_length=200)
    category: RootCauseCategory
    explanation: str = Field(min_length=20, max_length=3000)
    confidence_estimate: float = Field(
        ge=0, le=1, description="Subjective estimate between 0 and 1; not a calibrated probability"
    )
    supporting: list[Observation] = Field(min_length=1, max_length=10)
    contradicting: list[Observation] = Field(max_length=10)
    missing_information: list[str] = Field(max_length=10)
    code_location: CodeLocation | None


class Findings(Contract):
    outcome: Literal["likely_root_cause", "competing_hypotheses", "insufficient_evidence"]
    summary: str = Field(min_length=10, max_length=2000)
    hypotheses: list[HypothesisDraft] = Field(max_length=3)
    missing_information: list[str] = Field(max_length=10)
    recommended_next_steps: list[str] = Field(max_length=10)

    @model_validator(mode="after")
    def outcome_matches_hypotheses(self) -> Self:
        count = len(self.hypotheses)
        if self.outcome == "insufficient_evidence":
            if count:
                raise ValueError("insufficient_evidence must not include hypotheses")
            if not self.missing_information:
                raise ValueError("insufficient_evidence must state what information is missing")
        elif self.outcome == "likely_root_cause" and count != 1:
            raise ValueError("likely_root_cause requires exactly one hypothesis")
        elif self.outcome == "competing_hypotheses" and count < 2:
            raise ValueError("competing_hypotheses requires at least two hypotheses")
        return self
