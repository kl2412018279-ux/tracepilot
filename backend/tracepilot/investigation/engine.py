"""The investigation loop.

All progress is stored in Postgres after every step, and the model context is rebuilt from the
database each turn. A worker that picks up an abandoned job therefore continues from the last
completed step. No transaction is held open while a model or a tool is running.
"""

import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.config import Settings
from tracepilot.enums import (
    FailureCategory,
    InvestigationStatus,
    ModelCallStatus,
    ToolStatus,
)
from tracepilot.investigation import lifecycle
from tracepilot.investigation.contracts import Findings
from tracepilot.investigation.grounding import check_grounding
from tracepilot.jobs import queue
from tracepilot.jobs.queue import ClaimedJob
from tracepilot.models import (
    Evidence,
    Hypothesis,
    Investigation,
    ModelCall,
    Service,
    ToolExecution,
)
from tracepilot.providers.base import (
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderError,
    ToolCall,
    ToolDefinition,
)
from tracepilot.providers.caller import (
    Budget,
    BudgetExceeded,
    DeadlineExceeded,
    ModelCaller,
    Owner,
)
from tracepilot.providers.prompts import INVESTIGATION_SYSTEM, render_context
from tracepilot.services import audit
from tracepilot.states import is_terminal
from tracepilot.tools import sanitize
from tracepilot.tools.environment import Environment, ToolError, TransientToolError
from tracepilot.tools.registry import TOOLS, ToolOutput

logger = logging.getLogger(__name__)

SUBMIT = "submit_findings"
TOOL_ATTEMPTS = 2


class Stopped(Exception):
    """The investigation reached a terminal state elsewhere, for example by cancellation."""


class ToolFailures(Exception):
    pass


def describe_validation_error(exc: ValidationError) -> str:
    """Locations and messages only: never echo the rejected input."""
    problems = [
        f"{'.'.join(map(str, e['loc'])) or 'value'}: {e['msg']}"
        for e in exc.errors(include_input=False, include_url=False)
    ]
    return "; ".join(problems[:10])


class InvestigationEngine:
    def __init__(
        self,
        job: ClaimedJob,
        provider: ModelProvider,
        environment: Environment,
        settings: Settings,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._job = job
        self._id = job.subject_id
        self._provider = provider
        self._env = environment
        self._settings = settings
        self._sleep = sleep
        self._deadline = datetime.max.replace(tzinfo=UTC)
        self._limits: dict[str, Any] = {}

    # --- Transactions ---

    @contextmanager
    def _step(self) -> Iterator[tuple[Session, Investigation]]:
        """A fenced write: proves the lease, locks the row, and refuses if already finished."""
        with db.transaction() as session:
            queue.assert_lease(session, self._job)
            investigation = lifecycle.lock(session, self._id)
            if is_terminal(investigation.status):
                raise Stopped(investigation.status)
            yield session, investigation

    @contextmanager
    def _session(self) -> Iterator[Session]:
        with self._step() as (session, _):
            yield session

    # --- Loop ---

    def run(self) -> None:
        try:
            self._begin()
            caller = self._caller()
            while True:
                request = self._next_request()
                response, call_id = caller.call(request)
                if self._handle(caller, response, call_id):
                    return
        except Stopped as exc:
            logger.info("investigation already finished", extra={"status": str(exc)})
        except ProviderError as exc:
            self._fail(exc.category, str(exc))
        except BudgetExceeded as exc:
            self._fail(FailureCategory.BUDGET_EXCEEDED, str(exc))
        except DeadlineExceeded:
            limit = self._limits["investigation_deadline_seconds"]
            self._fail(FailureCategory.DEADLINE_EXCEEDED, f"not finished within {limit}s")
        except ToolFailures as exc:
            self._fail(FailureCategory.TOOL_FAILURES, str(exc))

    def _fail(self, category: FailureCategory, detail: str) -> None:
        try:
            with self._step() as (session, investigation):
                lifecycle.fail(session, investigation, category, detail)
        except Stopped:
            pass  # cancelled while the failure was on its way

    def _begin(self) -> None:
        with self._step() as (session, investigation):
            self._limits = investigation.limits
            if investigation.status is InvestigationStatus.RECEIVED:
                now = datetime.now(UTC)
                investigation.started_at = now
                investigation.deadline_at = now + timedelta(
                    seconds=self._limits["investigation_deadline_seconds"]
                )
                lifecycle.transition(
                    session,
                    investigation,
                    InvestigationStatus.COLLECTING_EVIDENCE,
                    "Investigation started",
                )
            else:
                lifecycle.add_event(
                    session, self._id, "resumed", "Resumed by a worker after an interruption"
                )
            assert investigation.deadline_at is not None
            self._deadline = investigation.deadline_at

    def _caller(self) -> ModelCaller:
        return ModelCaller(
            self._provider,
            Owner(investigation_id=self._id),
            Budget(
                self._limits["max_model_calls"],
                self._limits["max_total_tokens"],
                self._limits["max_cost_usd"],
            ),
            self._session,
            prompt_version=self._prompt_version(),
            max_attempts=self._settings.provider_max_attempts,
            backoff_seconds=self._settings.provider_backoff_seconds,
            pricing=self._settings.pricing(),
            seconds_left=self._seconds_left,
            sleep=self._sleep,
        )

    def _prompt_version(self) -> str:
        with db.transaction() as session:
            return session.get_one(Investigation, self._id).prompt_version

    def _seconds_left(self) -> float:
        return (self._deadline - datetime.now(UTC)).total_seconds()

    # --- Context ---

    def _next_request(self) -> ModelRequest:
        with self._step() as (session, investigation):
            if investigation.status is InvestigationStatus.COLLECTING_EVIDENCE:
                lifecycle.transition(
                    session,
                    investigation,
                    InvestigationStatus.ANALYZING,
                    f"Analyzing {len(investigation.evidence)} evidence items",
                )
            incident = investigation.incident
            context = {
                "incident": {
                    # People paste credentials into reports too.
                    "title": sanitize.redact(incident.title)[0],
                    "description": sanitize.redact(incident.description)[0],
                    "severity": incident.severity,
                    "service": incident.service.name,
                    "window_start": incident.window_start,
                    "window_end": incident.window_end,
                },
                "services": self._services(session, investigation),
                "evidence": [
                    {
                        "id": e.ref,
                        "kind": e.kind,
                        "title": e.title,
                        "truncated": e.truncated,
                        "content": e.content,
                    }
                    for e in investigation.evidence
                ],
                "tool_history": [
                    {
                        "tool": t.tool,
                        "arguments": t.arguments,
                        "status": t.status,
                        "detail": t.detail,
                        "evidence_id": t.evidence_ref,
                    }
                    for t in investigation.tool_executions
                ],
                "remaining_tool_calls": self._limits["max_tool_calls"]
                - len(investigation.tool_executions),
                "previous_errors": [c.detail for c in self._invalid_calls(session)],
            }
            allowed = set(investigation.tool_permissions)
        tools = [
            ToolDefinition(t.name, t.description, t.arguments.model_json_schema())
            for t in TOOLS.values()
            if t.permission in allowed
        ]
        tools.append(
            ToolDefinition(
                SUBMIT,
                "Finish the investigation with findings that quote the collected evidence.",
                Findings.model_json_schema(),
            )
        )
        return ModelRequest(
            INVESTIGATION_SYSTEM,
            render_context(context),
            tools,
            self._limits["max_output_tokens"],
            self._settings.provider_timeout_seconds,
        )

    def _services(self, session: Session, investigation: Investigation) -> list[str]:
        project_id = investigation.incident.project_id
        # In an evaluation, the services are those of the case, not of the whole project.
        snapshot = investigation.incident.snapshot
        if snapshot is not None:
            return sorted(snapshot["services"])
        query = select(Service.name).where(Service.project_id == project_id).order_by(Service.name)
        return list(session.scalars(query))

    def _invalid_calls(self, session: Session) -> list[ModelCall]:
        return list(
            session.scalars(
                select(ModelCall)
                .where(
                    ModelCall.investigation_id == self._id,
                    ModelCall.status == ModelCallStatus.INVALID_OUTPUT,
                )
                .order_by(ModelCall.created_at)
            )
        )

    # --- Responses ---

    def _handle(self, caller: ModelCaller, response: ModelResponse, call_id: uuid.UUID) -> bool:
        """Returns True once the investigation is finished."""
        problem = None
        if response.stop == "limit":
            problem = "output exceeded the configured token limit; be more concise"
        elif response.stop == "invalid":
            problem = "the provider could not produce output that matches the tool schema"
        elif any("\\u0000" in json.dumps(c.arguments) for c in response.tool_calls):
            problem = "tool arguments contain a NUL character"
        elif not response.tool_calls:
            problem = "the reply contained no tool call"
        elif any(c.name == SUBMIT for c in response.tool_calls):
            if len(response.tool_calls) > 1:
                problem = f"{SUBMIT} must be the only tool call in a reply"
            else:
                problem = self._finish(response.tool_calls[0].arguments)
                if problem is None:
                    return True
        else:
            self._collect(response.tool_calls)
            return False

        with self._step() as (session, investigation):
            caller.mark_invalid(session, call_id, problem)
            lifecycle.add_event(
                session, self._id, "model_output_rejected", f"Model output rejected: {problem}"
            )
            session.flush()
            if len(self._invalid_calls(session)) > self._limits["max_invalid_outputs"]:
                lifecycle.fail(
                    session, investigation, FailureCategory.INVALID_MODEL_OUTPUT, problem
                )
                return True
        return False

    def _finish(self, arguments: dict[str, Any]) -> str | None:
        """Validate and store findings. Returns a description of the problem if rejected."""
        try:
            findings = Findings.model_validate(arguments)
        except ValidationError as exc:
            return describe_validation_error(exc)
        with self._step() as (session, investigation):
            if violations := check_grounding(findings, investigation.evidence):
                return "; ".join(f"{v.code}: {v.detail}" for v in violations[:10])
            investigation.outcome = findings.outcome
            investigation.summary = findings.summary
            investigation.missing_information = findings.missing_information
            investigation.recommended_next_steps = findings.recommended_next_steps
            ranked = sorted(findings.hypotheses, key=lambda h: -h.confidence_estimate)
            for rank, draft in enumerate(ranked, 1):
                data = draft.model_dump(mode="json")
                session.add(Hypothesis(investigation_id=self._id, rank=rank, **data))
            if findings.outcome == "insufficient_evidence":
                status = InvestigationStatus.INSUFFICIENT_EVIDENCE
                message = "Finished without a root cause: the evidence is insufficient"
            else:
                status = InvestigationStatus.HYPOTHESIS_FORMED
                message = f"Finished with {len(ranked)} evidence-backed hypothesis(es)"
            lifecycle.transition(session, investigation, status, message)
            audit.record(
                session,
                investigation.incident.project_id,
                f"model:{investigation.provider}/{investigation.model}",
                "investigation.concluded",
                "investigation",
                self._id,
                outcome=findings.outcome,
            )
        return None

    # --- Tools ---

    def _collect(self, calls: list[ToolCall]) -> None:
        with self._step() as (session, investigation):
            turn = max((t.turn for t in investigation.tool_executions), default=0) + 1
            lifecycle.transition(
                session,
                investigation,
                InvestigationStatus.COLLECTING_EVIDENCE,
                "Collecting: " + ", ".join(c.name[:60] for c in calls[:10]),
            )
        for call in calls:
            if self._seconds_left() <= 0:
                raise DeadlineExceeded
            self._execute(call, turn)
        self._check_progress()

    def _check_progress(self) -> None:
        """Stop if nothing worked for several turns.

        Turns are counted, not calls: a model that requested several calls at once must see that
        they failed, and get the chance to abstain, before the investigation is given up.
        """
        useful = {ToolStatus.SUCCEEDED, ToolStatus.DUPLICATE}
        with self._step() as (_, investigation):
            by_turn: dict[int, bool] = {}
            for execution in investigation.tool_executions:
                worked = execution.status in useful
                by_turn[execution.turn] = by_turn.get(execution.turn, False) or worked
        limit = self._limits["max_failed_tool_turns"]
        recent = list(by_turn.values())[-limit:]
        if len(recent) == limit and not any(recent):
            raise ToolFailures(f"no tool call succeeded in {limit} consecutive turns")

    def _execute(self, call: ToolCall, turn: int) -> None:
        with self._step() as (session, investigation):
            history = list(investigation.tool_executions)
            limit = self._limits["max_tool_calls"]
            if len(history) >= limit:
                raise BudgetExceeded(f"tool call limit of {limit} reached")
            refusal = self._refusal(session, investigation, call, history)

        started = time.perf_counter()
        attempts, output = 0, None
        if refusal is None:
            status, detail = ToolStatus.SUCCEEDED, None
            tool = TOOLS[call.name]
            arguments = tool.arguments.model_validate(call.arguments)
            while output is None:
                attempts += 1
                try:
                    output = tool.run(self._env, arguments)
                except TransientToolError as exc:
                    if attempts == TOOL_ATTEMPTS:
                        status, detail = ToolStatus.FAILED, str(exc)
                        break
                    self._sleep(self._settings.provider_backoff_seconds)
                except ToolError as exc:
                    status, detail = ToolStatus.FAILED, str(exc)
                    break
        else:
            status, detail, existing = refusal

        with self._step() as (session, investigation):
            execution = ToolExecution(
                investigation_id=self._id,
                seq=len(history) + 1,
                turn=turn,
                tool=call.name[:100],
                arguments=call.arguments,
                status=status,
                detail=detail,
                attempts=attempts,
                duration_ms=round((time.perf_counter() - started) * 1000),
                evidence_ref=existing if refusal else None,
            )
            session.add(execution)
            session.flush()
            if output is not None:
                evidence = self._store(session, execution, output)
                execution.evidence_ref = evidence.ref
                message = f"{call.name} → {evidence.ref}: {evidence.title}"
            else:
                message = f"{call.name[:100]} {status.replace('_', ' ')}: {detail}"
            lifecycle.add_event(session, self._id, f"tool_{status}", message)
            if status is ToolStatus.DENIED:
                audit.record(
                    session,
                    investigation.incident.project_id,
                    f"model:{investigation.provider}/{investigation.model}",
                    "tool.denied",
                    "investigation",
                    self._id,
                    tool=call.name[:100],
                    reason=detail,
                )

    def _refusal(
        self,
        session: Session,
        investigation: Investigation,
        call: ToolCall,
        history: list[ToolExecution],
    ) -> tuple[ToolStatus, str, str | None] | None:
        """Decide in code whether a requested call may run. The prompt plays no part in this."""
        tool = TOOLS.get(call.name)
        if tool is None:
            return ToolStatus.DENIED, "unknown tool", None
        if tool.permission not in investigation.tool_permissions:
            return ToolStatus.DENIED, f"permission '{tool.permission}' is not granted", None
        try:
            arguments = tool.arguments.model_validate(call.arguments)
        except ValidationError as exc:
            return ToolStatus.INVALID_ARGUMENTS, describe_validation_error(exc), None
        service = getattr(arguments, "service", None)
        if service is not None and service not in self._services(session, investigation):
            return ToolStatus.DENIED, "service is outside this investigation's project", None
        signature = (call.name, json.dumps(call.arguments, sort_keys=True))
        for earlier in history:
            if (earlier.tool, json.dumps(earlier.arguments, sort_keys=True)) != signature:
                continue
            if earlier.status in (ToolStatus.SUCCEEDED, ToolStatus.DUPLICATE):
                ref = earlier.evidence_ref
                return ToolStatus.DUPLICATE, f"already collected as {ref}", ref
            if earlier.status is ToolStatus.FAILED:
                return ToolStatus.DENIED, "this exact call already failed", None
        return None

    def _store(self, session: Session, execution: ToolExecution, output: ToolOutput) -> Evidence:
        content, redactions = sanitize.redact(output.content)
        content, truncated = sanitize.truncate(content, self._limits["max_evidence_chars"])
        last = session.scalar(
            select(func.max(Evidence.seq)).where(Evidence.investigation_id == self._id)
        )
        locator = dict(output.locator)
        if truncated and "end_line" in locator:
            locator["end_line"] = locator["start_line"] + content.count("\n")
        evidence = Evidence(
            investigation_id=self._id,
            tool_execution_id=execution.id,
            seq=(last or 0) + 1,
            kind=output.kind,
            title=output.title[:300],
            content=content,
            content_sha256=hashlib.sha256(content.encode()).hexdigest(),
            locator=locator,
            truncated=truncated,
            redactions=redactions,
            instruction_like=sanitize.looks_like_instructions(content),
        )
        session.add(evidence)
        session.flush()
        return evidence
