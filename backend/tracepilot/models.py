"""Persistent schema. See docs/ARCHITECTURE.md for the reasoning behind each table."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from tracepilot.enums import (
    ApprovalStatus,
    FailureCategory,
    IncidentStatus,
    InvestigationStatus,
    JobKind,
    JobStatus,
    ModelCallStatus,
    PatchStatus,
    Role,
    Severity,
    ToolStatus,
    ValidationStatus,
)


class EnumText(TypeDecorator[StrEnum]):
    """Store a StrEnum by value in a text column; pair it with a CHECK constraint."""

    impl = String(40)
    cache_ok = True

    def __init__(self, enum_type: type[StrEnum]) -> None:
        super().__init__()
        self.enum_type = enum_type

    def process_bind_param(self, value: StrEnum | str | None, dialect: Dialect) -> str | None:
        return None if value is None else self.enum_type(value).value

    def process_result_value(self, value: str | None, dialect: Dialect) -> StrEnum | None:
        return None if value is None else self.enum_type(value)


def one_of(column: str, enum_type: type[StrEnum]) -> CheckConstraint:
    values = ", ".join(f"'{member.value}'" for member in enum_type)
    return CheckConstraint(f"{column} IN ({values})", name=f"{column}_valid")


_COLUMN_TYPES: dict[Any, Any] = {
    datetime: DateTime(timezone=True),
    dict[str, Any]: JSONB,
    list[Any]: JSONB,
} | {
    enum_type: EnumText(enum_type)
    for enum_type in (
        ApprovalStatus,
        FailureCategory,
        IncidentStatus,
        InvestigationStatus,
        JobKind,
        JobStatus,
        ModelCallStatus,
        PatchStatus,
        Role,
        Severity,
        ToolStatus,
        ValidationStatus,
    )
}


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = _COLUMN_TYPES

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


def _fk(target: str, index: bool = True) -> Any:
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), index=index)


class User(Base):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)


class Project(Base):
    __tablename__ = "projects"
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    # Holds the traces of evaluation runs; excluded from operational dashboards.
    is_evaluation: Mapped[bool] = mapped_column(default=False)
    services: Mapped[list["Service"]] = relationship(back_populates="project")


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "project_id"), one_of("role", Role))
    user_id: Mapped[uuid.UUID] = _fk("users.id", index=False)
    project_id: Mapped[uuid.UUID] = _fk("projects.id")
    role: Mapped[Role]


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    project_id: Mapped[uuid.UUID] = _fk("projects.id", index=False)
    name: Mapped[str] = mapped_column(String(100))
    project: Mapped[Project] = relationship(back_populates="services")


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        # Ingestion idempotency: one incident per (project, external_id).
        UniqueConstraint("project_id", "external_id"),
        Index("ix_incidents_project_created", "project_id", "created_at"),
        one_of("severity", Severity),
        one_of("status", IncidentStatus),
        CheckConstraint("window_end > window_start", name="window_ordered"),
    )
    project_id: Mapped[uuid.UUID] = _fk("projects.id", index=False)
    service_id: Mapped[uuid.UUID] = _fk("services.id")
    external_id: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[Severity]
    status: Mapped[IncidentStatus] = mapped_column(default=IncidentStatus.OPEN)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    window_start: Mapped[datetime]
    window_end: Mapped[datetime]
    # Frozen telemetry and source for evaluation cases; NULL means query live systems.
    snapshot: Mapped[dict[str, Any] | None]
    project: Mapped[Project] = relationship()
    service: Mapped[Service] = relationship()
    investigations: Mapped[list["Investigation"]] = relationship(
        back_populates="incident", order_by="Investigation.created_at.desc()"
    )


class Job(Base):
    """Durable queue entry, claimed with FOR UPDATE SKIP LOCKED."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_claim", "kind", "run_after", postgresql_where=text("status = 'queued'")),
        one_of("kind", JobKind),
        one_of("status", JobStatus),
    )
    kind: Mapped[JobKind]
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    correlation_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[JobStatus] = mapped_column(default=JobStatus.QUEUED)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int]
    run_after: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    # Rotates on every claim, so a worker that lost its lease cannot write any more.
    lease_token: Mapped[uuid.UUID | None]
    lease_expires_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        Index(
            "uq_investigations_active_incident",
            "incident_id",
            unique=True,
            postgresql_where=text("status IN ('received', 'collecting_evidence', 'analyzing')"),
        ),
        one_of("status", InvestigationStatus),
        one_of("failure_category", FailureCategory),
    )
    incident_id: Mapped[uuid.UUID] = _fk("incidents.id")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[InvestigationStatus] = mapped_column(default=InvestigationStatus.RECEIVED)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    # Limits and tool permissions are frozen at creation so later config changes don't apply.
    limits: Mapped[dict[str, Any]]
    tool_permissions: Mapped[list[Any]]
    started_at: Mapped[datetime | None]
    deadline_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    failure_category: Mapped[FailureCategory | None]
    failure_detail: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(40))
    summary: Mapped[str | None] = mapped_column(Text)
    missing_information: Mapped[list[Any]] = mapped_column(default=list)
    recommended_next_steps: Mapped[list[Any]] = mapped_column(default=list)

    incident: Mapped[Incident] = relationship(back_populates="investigations")
    events: Mapped[list["InvestigationEvent"]] = relationship(order_by="InvestigationEvent.seq")
    evidence: Mapped[list["Evidence"]] = relationship(order_by="Evidence.seq")
    tool_executions: Mapped[list["ToolExecution"]] = relationship(order_by="ToolExecution.seq")
    hypotheses: Mapped[list["Hypothesis"]] = relationship(order_by="Hypothesis.rank")
    model_calls: Mapped[list["ModelCall"]] = relationship(
        order_by="ModelCall.created_at", primaryjoin="Investigation.id==ModelCall.investigation_id"
    )
    patches: Mapped[list["PatchProposal"]] = relationship(
        back_populates="investigation", order_by="PatchProposal.created_at.desc()"
    )


class InvestigationEvent(Base):
    """Append-only timeline of one investigation."""

    __tablename__ = "investigation_events"
    __table_args__ = (UniqueConstraint("investigation_id", "seq"),)
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id", index=False)
    seq: Mapped[int]
    type: Mapped[str] = mapped_column(String(40))
    from_status: Mapped[str | None] = mapped_column(String(40))
    to_status: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)


class ToolExecution(Base):
    __tablename__ = "tool_executions"
    __table_args__ = (UniqueConstraint("investigation_id", "seq"), one_of("status", ToolStatus))
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id", index=False)
    seq: Mapped[int]
    # Calls requested in the same model reply share a turn.
    turn: Mapped[int]
    tool: Mapped[str] = mapped_column(String(100))
    arguments: Mapped[dict[str, Any]]
    status: Mapped[ToolStatus]
    detail: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=1)
    duration_ms: Mapped[int]
    evidence_ref: Mapped[str | None] = mapped_column(String(10))


class Evidence(Base):
    """Immutable record of what a tool returned, after redaction and truncation."""

    __tablename__ = "evidence"
    __table_args__ = (UniqueConstraint("investigation_id", "seq"),)
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id", index=False)
    tool_execution_id: Mapped[uuid.UUID] = _fk("tool_executions.id")
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str] = mapped_column(String(64))
    locator: Mapped[dict[str, Any]]
    truncated: Mapped[bool] = mapped_column(default=False)
    redactions: Mapped[int] = mapped_column(default=0)
    instruction_like: Mapped[bool] = mapped_column(default=False)

    @property
    def ref(self) -> str:
        return f"E{self.seq}"


class Hypothesis(Base):
    __tablename__ = "hypotheses"
    __table_args__ = (
        UniqueConstraint("investigation_id", "rank"),
        CheckConstraint("confidence_estimate BETWEEN 0 AND 1", name="confidence_range"),
    )
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id", index=False)
    rank: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(40))
    explanation: Mapped[str] = mapped_column(Text)
    confidence_estimate: Mapped[float]
    supporting: Mapped[list[Any]]
    contradicting: Mapped[list[Any]]
    missing_information: Mapped[list[Any]]
    code_location: Mapped[dict[str, Any] | None]


class ModelCall(Base):
    """One provider attempt, retries included. Inserted before the call so crashes are visible."""

    __tablename__ = "model_calls"
    __table_args__ = (
        CheckConstraint("num_nonnulls(investigation_id, patch_id) = 1", name="one_owner"),
        one_of("status", ModelCallStatus),
    )
    investigation_id: Mapped[uuid.UUID | None] = _fk("investigations.id")
    patch_id: Mapped[uuid.UUID | None] = _fk("patch_proposals.id")
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    attempt: Mapped[int]
    status: Mapped[ModelCallStatus] = mapped_column(default=ModelCallStatus.IN_PROGRESS)
    error_category: Mapped[str | None] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None]
    # NULL means "not reported", which is different from zero.
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_usd: Mapped[float | None]


class PatchProposal(Base):
    __tablename__ = "patch_proposals"
    __table_args__ = (
        Index(
            "uq_patch_proposals_generating",
            "investigation_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'generating')"),
        ),
        one_of("status", PatchStatus),
    )
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[PatchStatus] = mapped_column(default=PatchStatus.QUEUED)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[list[Any]] = mapped_column(default=list)
    expected_failure: Mapped[str | None] = mapped_column(Text)
    # Hash over every file's path, base and new content. Validation and approval bind to it.
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    failure_detail: Mapped[str | None] = mapped_column(Text)
    investigation: Mapped[Investigation] = relationship(back_populates="patches")
    files: Mapped[list["PatchFile"]] = relationship(order_by="PatchFile.path")
    validations: Mapped[list["ValidationRun"]] = relationship(
        back_populates="patch", order_by="ValidationRun.created_at.desc()"
    )
    approvals: Mapped[list["ApprovalRequest"]] = relationship(
        back_populates="patch", order_by="ApprovalRequest.created_at.desc()"
    )


class PatchFile(Base):
    __tablename__ = "patch_files"
    __table_args__ = (
        UniqueConstraint("patch_id", "path"),
        CheckConstraint("role IN ('source', 'regression_test')", name="role_valid"),
    )
    patch_id: Mapped[uuid.UUID] = _fk("patch_proposals.id", index=False)
    path: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20))
    base_sha256: Mapped[str | None] = mapped_column(String(64))
    new_content: Mapped[str] = mapped_column(Text)
    diff: Mapped[str] = mapped_column(Text)
    additions: Mapped[int]
    deletions: Mapped[int]


class ValidationRun(Base):
    __tablename__ = "validation_runs"
    __table_args__ = (
        Index(
            "uq_validation_runs_active",
            "patch_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        one_of("status", ValidationStatus),
    )
    patch_id: Mapped[uuid.UUID] = _fk("patch_proposals.id")
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[ValidationStatus] = mapped_column(default=ValidationStatus.QUEUED)
    patch_sha256: Mapped[str] = mapped_column(String(64))
    isolation: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Set only once the candidate fix was really written into a sandbox workspace.
    patch_applied: Mapped[bool] = mapped_column(default=False)
    cleanup_ok: Mapped[bool | None]
    detail: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]
    patch: Mapped[PatchProposal] = relationship(back_populates="validations")
    test_runs: Mapped[list["TestRun"]] = relationship(order_by="TestRun.seq")


class TestRun(Base):
    """One executed test command. A row exists only if the command was actually started."""

    __test__ = False
    __tablename__ = "test_runs"
    __table_args__ = (
        UniqueConstraint("validation_id", "seq"),
        CheckConstraint("outcome IN ('passed', 'failed', 'error', 'timeout')", name="outcome"),
    )
    validation_id: Mapped[uuid.UUID] = _fk("validation_runs.id", index=False)
    seq: Mapped[int]
    phase: Mapped[str] = mapped_column(String(40))
    command: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(20))
    expected: Mapped[str] = mapped_column(String(20))
    met_expectation: Mapped[bool]
    exit_code: Mapped[int | None]
    tests_passed: Mapped[int]
    tests_failed: Mapped[int]
    duration_ms: Mapped[int]
    output: Mapped[str] = mapped_column(Text)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (
        Index(
            "uq_approval_requests_pending",
            "patch_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        one_of("status", ApprovalStatus),
        CheckConstraint("decided_by <> requested_by", name="separate_reviewer"),
    )
    patch_id: Mapped[uuid.UUID] = _fk("patch_proposals.id")
    patch_sha256: Mapped[str] = mapped_column(String(64))
    # The validation the reviewer is looking at; NULL means the patch was never executed.
    validation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("validation_runs.id"))
    status: Mapped[ApprovalStatus] = mapped_column(default=ApprovalStatus.PENDING)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(Text)
    acknowledged_unvalidated: Mapped[bool] = mapped_column(default=False)
    patch: Mapped[PatchProposal] = relationship(back_populates="approvals")
    requester: Mapped[User] = relationship(foreign_keys=[requested_by])
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by])


class AuditEvent(Base):
    """Who did what. Written in the same transaction as the action it describes."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_project_created", "project_id", "created_at"),)
    project_id: Mapped[uuid.UUID] = _fk("projects.id", index=False)
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID] = mapped_column(index=True)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    project_id: Mapped[uuid.UUID] = _fk("projects.id")
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    dataset_version: Mapped[str] = mapped_column(String(40))
    dataset_sha256: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict[str, Any]]
    metrics: Mapped[dict[str, Any] | None]
    finished_at: Mapped[datetime | None]
    results: Mapped[list["EvaluationResult"]] = relationship(order_by="EvaluationResult.case_id")


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (UniqueConstraint("run_id", "case_id"),)
    run_id: Mapped[uuid.UUID] = _fk("evaluation_runs.id", index=False)
    investigation_id: Mapped[uuid.UUID] = _fk("investigations.id")
    case_id: Mapped[str] = mapped_column(String(100))
    scores: Mapped[dict[str, Any]]
