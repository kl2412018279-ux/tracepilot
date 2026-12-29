"""Request and response contracts. The frontend's types are generated from these."""

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from tracepilot.enums import (
    ApprovalStatus,
    FailureCategory,
    IncidentStatus,
    InvestigationStatus,
    ModelCallStatus,
    PatchStatus,
    Role,
    Severity,
    ToolStatus,
    ValidationStatus,
)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    correlation_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- Requests ---


class IncidentCreate(Request):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "example": {
                "project": "freightflow",
                "service": "shipment-api",
                "title": "Shipment bookings time out",
                "severity": "high",
                "window_start": "2026-01-01T10:00:00Z",
                "window_end": "2026-01-01T10:05:00Z",
                "external_id": "alert-1234",
            }
        },
    )
    project: str = Field(max_length=50)
    service: str = Field(max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=5000)
    severity: Severity
    window_start: AwareDatetime
    window_end: AwareDatetime
    external_id: str | None = Field(
        default=None, min_length=1, max_length=200, description="Idempotency key of the source"
    )

    @model_validator(mode="after")
    def window_is_ordered(self) -> Self:
        if self.window_end <= self.window_start:
            raise ValueError("window_end must be after window_start")
        if "\0" in self.title + self.description + (self.external_id or ""):
            raise ValueError("NUL characters are not allowed")
        return self


class IncidentUpdate(Request):
    status: IncidentStatus


class InvestigationCreate(Request):
    provider: Literal["deterministic", "anthropic", "ollama"] | None = Field(
        default=None, description="Defaults to the server's configured provider"
    )


class ApprovalDecision(Request):
    decision: Literal["approve", "reject"]
    reason: str = Field(default="", max_length=2000, pattern=r"^[^\x00]*$")
    acknowledge_unvalidated: bool = False


# --- Responses ---


class MembershipOut(BaseModel):
    project_id: uuid.UUID
    project: str
    role: Role
    is_evaluation: bool


class MeOut(BaseModel):
    id: uuid.UUID
    name: str
    memberships: list[MembershipOut]


class InvestigationSummary(Out):
    id: uuid.UUID
    incident_id: uuid.UUID
    status: InvestigationStatus
    provider: str
    model: str
    outcome: str | None
    failure_category: FailureCategory | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class IncidentOut(Out):
    id: uuid.UUID
    project_id: uuid.UUID
    project: str
    service: str
    external_id: str | None
    title: str
    description: str
    severity: Severity
    status: IncidentStatus
    is_synthetic: bool
    window_start: datetime
    window_end: datetime
    created_at: datetime
    latest_investigation: InvestigationSummary | None


class IncidentDetail(IncidentOut):
    investigations: list[InvestigationSummary]


class EventOut(Out):
    seq: int
    type: str
    from_status: str | None
    to_status: str | None
    message: str
    created_at: datetime


class EvidenceOut(Out):
    id: uuid.UUID
    ref: str
    kind: str
    title: str
    content: str
    locator: dict[str, Any]
    truncated: bool
    redactions: int
    instruction_like: bool
    created_at: datetime


class ToolExecutionOut(Out):
    seq: int
    tool: str
    arguments: dict[str, Any]
    status: ToolStatus
    detail: str | None
    attempts: int
    duration_ms: int
    evidence_ref: str | None
    created_at: datetime


class ObservationOut(BaseModel):
    evidence_id: str
    quote: str
    interpretation: str


class CodeLocationOut(BaseModel):
    evidence_id: str
    path: str
    start_line: int
    end_line: int


class HypothesisOut(Out):
    rank: int
    title: str
    category: str
    explanation: str
    confidence_estimate: float
    supporting: list[ObservationOut]
    contradicting: list[ObservationOut]
    missing_information: list[str]
    code_location: CodeLocationOut | None


class ModelCallOut(Out):
    provider: str
    model: str
    prompt_version: str
    attempt: int
    status: ModelCallStatus
    error_category: str | None
    detail: str | None
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    created_at: datetime


class UsageOut(BaseModel):
    """Totals over recorded calls. A null total means that no call reported the value."""

    calls: int
    failed_calls: int
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int


class PatchSummary(Out):
    id: uuid.UUID
    status: PatchStatus
    created_at: datetime


class InvestigationDetail(InvestigationSummary):
    incident: IncidentOut
    prompt_version: str
    limits: dict[str, Any]
    tool_permissions: list[str]
    deadline_at: datetime | None
    failure_detail: str | None
    summary: str | None
    missing_information: list[str]
    recommended_next_steps: list[str]
    events: list[EventOut]
    evidence: list[EvidenceOut]
    tool_executions: list[ToolExecutionOut]
    hypotheses: list[HypothesisOut]
    model_calls: list[ModelCallOut]
    usage: UsageOut
    patches: list[PatchSummary]


class PatchFileOut(Out):
    path: str
    role: str
    diff: str
    additions: int
    deletions: int


class TestRunOut(Out):
    seq: int
    phase: str
    command: str
    outcome: str
    expected: str
    met_expectation: bool
    exit_code: int | None
    tests_passed: int
    tests_failed: int
    duration_ms: int
    output: str


class ValidationOut(Out):
    id: uuid.UUID
    status: ValidationStatus
    isolation: dict[str, Any]
    patch_applied: bool
    cleanup_ok: bool | None
    detail: str | None
    created_at: datetime
    finished_at: datetime | None
    test_runs: list[TestRunOut]


class ApprovalOut(BaseModel):
    id: uuid.UUID
    patch_id: uuid.UUID
    incident_title: str
    patch_summary: str | None
    status: ApprovalStatus
    validated: bool
    requested_by: str
    requested_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    reason: str | None
    acknowledged_unvalidated: bool
    requested_by_me: bool


class PatchFacts(BaseModel):
    """What has actually happened to a patch. Each fact is independent of the others."""

    generated: bool
    applied_in_sandbox: bool
    tests_executed: bool
    tests_passed: bool
    human_approved: bool
    # TracePilot has no code path that pushes, merges or deploys, so this is always false.
    external_action_completed: bool = False


class PatchDetail(Out):
    id: uuid.UUID
    investigation_id: uuid.UUID
    incident_title: str
    status: PatchStatus
    provider: str
    model: str
    prompt_version: str
    summary: str | None
    rationale: str | None
    limitations: list[str]
    expected_failure: str | None
    content_sha256: str | None
    failure_detail: str | None
    created_at: datetime
    validation_mode: Literal["review_only", "docker"]
    facts: PatchFacts
    files: list[PatchFileOut]
    validations: list[ValidationOut]
    approvals: list[ApprovalOut]
    usage: UsageOut


class AuditOut(Out):
    id: uuid.UUID
    actor: str
    action: str
    subject_type: str
    subject_id: uuid.UUID
    data: dict[str, Any]
    created_at: datetime


class DashboardOut(BaseModel):
    incidents_open: int
    investigations_active: int
    approvals_pending: int
    # Finished investigations by final status, over all time.
    investigations_finished: dict[InvestigationStatus, int]
    recent_incidents: list[IncidentOut]
    recent_activity: list[AuditOut]


class ProviderOut(BaseModel):
    name: str
    model: str | None
    configured: bool
    is_default: bool
    is_ai: bool


class SettingsOut(BaseModel):
    demo_mode: bool
    providers: list[ProviderOut]
    validation_mode: Literal["review_only", "docker"]
    cost_tracking: bool
    limits: dict[str, Any]


class ScenarioOut(BaseModel):
    id: str
    title: str
    description: str


class EvaluationSummary(Out):
    id: uuid.UUID
    provider: str
    model: str
    prompt_version: str
    dataset_version: str
    parameters: dict[str, Any]
    metrics: dict[str, Any] | None
    created_at: datetime
    finished_at: datetime | None


class EvaluationResultOut(Out):
    case_id: str
    investigation_id: uuid.UUID
    scores: dict[str, Any]


class EvaluationDetail(EvaluationSummary):
    results: list[EvaluationResultOut]


class ComparisonOut(BaseModel):
    baseline_id: uuid.UUID
    candidate_id: uuid.UUID
    comparable: bool
    note: str | None
    metrics: list[dict[str, Any]]
    regressed_cases: list[str]
    improved_cases: list[str]


class HealthOut(BaseModel):
    status: str
