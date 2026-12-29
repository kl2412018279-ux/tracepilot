"""Background job: ask the provider for a patch draft, check it, and store it as a proposal."""

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.config import Settings
from tracepilot.enums import FailureCategory, ModelCallStatus, PatchStatus
from tracepilot.investigation.engine import describe_validation_error
from tracepilot.jobs import queue
from tracepilot.jobs.queue import ClaimedJob
from tracepilot.models import ModelCall, PatchFile, PatchProposal
from tracepilot.patching.build import (
    TEST_DIRECTORY,
    BuiltFile,
    PatchRejected,
    build_patch,
    patch_digest,
)
from tracepilot.patching.contracts import PatchDecline, PatchDraft
from tracepilot.providers.base import (
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderError,
    ToolDefinition,
)
from tracepilot.providers.caller import (
    FAILURES,
    Budget,
    BudgetExceeded,
    DeadlineExceeded,
    ModelCaller,
    Owner,
)
from tracepilot.providers.prompts import PATCH_SYSTEM, render_context
from tracepilot.services import audit
from tracepilot.states import check_transition, is_terminal
from tracepilot.tools import sanitize
from tracepilot.tools.environment import Environment

_TOOLS = [
    ToolDefinition(
        "submit_patch",
        "Submit a minimal fix together with a regression test.",
        PatchDraft.model_json_schema(),
    ),
    ToolDefinition(
        "decline_patch",
        "State that no small, well-supported fix can be proposed.",
        PatchDecline.model_json_schema(),
    ),
]


class PatchGenerator:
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
        self._deadline = datetime.now(UTC) + timedelta(
            seconds=settings.investigation_deadline_seconds
        )

    @contextmanager
    def _step(self) -> Iterator[tuple[Session, PatchProposal]]:
        with db.transaction() as session:
            queue.assert_lease(session, self._job)
            patch = session.execute(
                select(PatchProposal).where(PatchProposal.id == self._id).with_for_update()
            ).scalar_one()
            yield session, patch

    @contextmanager
    def _session(self) -> Iterator[Session]:
        with self._step() as (session, _):
            yield session

    def run(self) -> None:
        with self._step() as (_, patch):
            if patch.status is PatchStatus.QUEUED:
                patch.status = PatchStatus.GENERATING
            elif patch.status is not PatchStatus.GENERATING:
                return
            prompt_version = patch.prompt_version
        caller = ModelCaller(
            self._provider,
            Owner(patch_id=self._id),
            Budget(
                self._settings.max_model_calls,
                self._settings.max_total_tokens,
                self._settings.max_cost_usd,
            ),
            self._session,
            prompt_version=prompt_version,
            max_attempts=self._settings.provider_max_attempts,
            backoff_seconds=self._settings.provider_backoff_seconds,
            pricing=self._settings.pricing(),
            seconds_left=lambda: (self._deadline - datetime.now(UTC)).total_seconds(),
            sleep=self._sleep,
        )
        try:
            while not self._attempt(caller):
                pass
        except ProviderError as exc:
            self._fail(exc.category, str(exc))
        except (BudgetExceeded, DeadlineExceeded) as exc:
            self._fail(FAILURES[type(exc)], str(exc) or "generation took too long")

    def _attempt(self, caller: ModelCaller) -> bool:
        """One model round trip. Returns True once the proposal has left GENERATING."""
        with self._step() as (_, patch):
            hypothesis = patch.investigation.hypotheses[0]
            paths = {
                str(e.locator["path"]) for e in patch.investigation.evidence if "path" in e.locator
            }
            description: dict[str, Any] = {
                "title": hypothesis.title,
                "category": hypothesis.category,
                "explanation": hypothesis.explanation,
                "code_location": hypothesis.code_location,
                "supporting": hypothesis.supporting,
            }
        # Reads whole files again, because evidence may be a line range or truncated.
        sources = {p: self._env.read_file(p) for p in sorted(paths)}
        # Files with secrets are withheld: a redacted copy could not be patched faithfully.
        readable = {p: s for p, s in sources.items() if sanitize.redact(s)[1] == 0}
        errors = self._previous_errors()
        context = {
            "hypothesis": description,
            "source_files": readable,
            "test_directory": TEST_DIRECTORY,
            "previous_errors": errors,
        }
        request = ModelRequest(
            PATCH_SYSTEM,
            render_context(context),
            _TOOLS,
            self._settings.max_output_tokens,
            self._settings.provider_timeout_seconds,
        )
        response, call_id = caller.call(request)
        try:
            parsed = self._parse(response)
            files = (
                build_patch(parsed, readable, set(self._env.list_files()))
                if isinstance(parsed, PatchDraft)
                else []
            )
        except (PatchRejected, ValidationError) as exc:
            problem = (
                describe_validation_error(exc) if isinstance(exc, ValidationError) else str(exc)
            )
            with self._session() as session:
                caller.mark_invalid(session, call_id, problem)
            if len(errors) + 1 > self._settings.max_invalid_outputs:
                self._fail(FailureCategory.INVALID_MODEL_OUTPUT, problem)
                return True
            return False
        self._store(parsed, files)
        return True

    def _parse(self, response: ModelResponse) -> PatchDraft | PatchDecline:
        if response.stop == "limit":
            raise PatchRejected("output exceeded the configured token limit; be more concise")
        if response.stop != "complete" or len(response.tool_calls) != 1:
            raise PatchRejected("the reply must be exactly one tool call")
        call = response.tool_calls[0]
        if "\\u0000" in json.dumps(call.arguments):
            raise PatchRejected("arguments contain a NUL character")
        if call.name == "submit_patch":
            return PatchDraft.model_validate(call.arguments)
        if call.name == "decline_patch":
            return PatchDecline.model_validate(call.arguments)
        raise PatchRejected("only submit_patch and decline_patch are available")

    def _previous_errors(self) -> list[str | None]:
        with db.transaction() as session:
            return list(
                session.scalars(
                    select(ModelCall.detail)
                    .where(
                        ModelCall.patch_id == self._id,
                        ModelCall.status == ModelCallStatus.INVALID_OUTPUT,
                    )
                    .order_by(ModelCall.created_at)
                )
            )

    def _store(self, parsed: PatchDraft | PatchDecline, files: list[BuiltFile]) -> None:
        with self._step() as (session, patch):
            if isinstance(parsed, PatchDecline):
                target = PatchStatus.DECLINED
                patch.failure_detail = parsed.reason
            else:
                target = PatchStatus.PROPOSED
                patch.summary = parsed.summary
                patch.rationale = parsed.rationale
                patch.limitations = parsed.limitations
                patch.expected_failure = parsed.regression_test.expected_failure
                patch.content_sha256 = patch_digest(files)
                session.add_all(PatchFile(patch_id=patch.id, **vars(f)) for f in files)
            check_transition(patch.status, target)
            patch.status = target
            audit.record(
                session,
                patch.investigation.incident.project_id,
                f"model:{patch.provider}/{patch.model}",
                f"patch.{target}",
                "patch",
                patch.id,
                sha256=patch.content_sha256,
            )

    def _fail(self, category: FailureCategory, detail: str) -> None:
        with self._step() as (session, patch):
            fail_patch(session, patch, category, detail)


def fail_patch(
    session: Session, patch: PatchProposal, category: FailureCategory, detail: str
) -> None:
    if is_terminal(patch.status):
        return
    check_transition(patch.status, PatchStatus.GENERATION_FAILED)
    patch.status = PatchStatus.GENERATION_FAILED
    patch.failure_detail = f"{category}: {detail}"
    audit.record(
        session,
        patch.investigation.incident.project_id,
        "worker",
        "patch.generation_failed",
        "patch",
        patch.id,
        category=category,
    )
