from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    RESPONDER = "responder"
    REVIEWER = "reviewer"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(StrEnum):
    """Managed by people. The investigation has its own lifecycle."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class InvestigationStatus(StrEnum):
    RECEIVED = "received"
    COLLECTING_EVIDENCE = "collecting_evidence"
    ANALYZING = "analyzing"
    HYPOTHESIS_FORMED = "hypothesis_formed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class PatchStatus(StrEnum):
    """Review workflow of a proposal. Says nothing about test results: see ValidationStatus."""

    QUEUED = "queued"
    GENERATING = "generating"
    PROPOSED = "proposed"
    DECLINED = "declined"
    GENERATION_FAILED = "generation_failed"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class ValidationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class JobKind(StrEnum):
    INVESTIGATION = "investigation"
    PATCH_GENERATION = "patch_generation"
    VALIDATION = "validation"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    DEAD = "dead"


class ToolStatus(StrEnum):
    SUCCEEDED = "succeeded"
    DUPLICATE = "duplicate"
    FAILED = "failed"
    INVALID_ARGUMENTS = "invalid_arguments"
    DENIED = "denied"


class ModelCallStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    OK = "ok"
    INVALID_OUTPUT = "invalid_output"
    ERROR = "error"


class FailureCategory(StrEnum):
    PROVIDER_TIMEOUT = "provider_timeout"
    PROVIDER_RATE_LIMITED = "provider_rate_limited"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    PROVIDER_REJECTED = "provider_rejected"
    PROVIDER_REFUSED = "provider_refused"
    PROVIDER_NOT_CONFIGURED = "provider_not_configured"
    INVALID_MODEL_OUTPUT = "invalid_model_output"
    TOOL_FAILURES = "tool_failures"
    BUDGET_EXCEEDED = "budget_exceeded"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    WORKER_LOST = "worker_lost"
    INTERNAL_ERROR = "internal_error"
