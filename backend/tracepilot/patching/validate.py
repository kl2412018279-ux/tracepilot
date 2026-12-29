"""Background job: run the regression test without and with the fix, then the existing suite."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.enums import ValidationStatus
from tracepilot.jobs import queue
from tracepilot.jobs.queue import ClaimedJob
from tracepilot.models import TestRun, ValidationRun
from tracepilot.patching.build import sha256
from tracepilot.patching.sandbox import ISOLATION, Sandbox, SandboxError, SandboxResult
from tracepilot.services import audit
from tracepilot.states import check_transition, is_terminal
from tracepilot.tools.environment import Environment, ToolError


@dataclass(frozen=True)
class Phase:
    name: str
    with_fix: bool
    targets: tuple[str, ...]
    expected: str


class PatchValidator:
    def __init__(self, job: ClaimedJob, sandbox: Sandbox, environment: Environment) -> None:
        self._job = job
        self._id = job.subject_id
        self._sandbox = sandbox
        self._env = environment

    @contextmanager
    def _step(self) -> Iterator[tuple[Session, ValidationRun]]:
        with db.transaction() as session:
            queue.assert_lease(session, self._job)
            run = session.execute(
                select(ValidationRun).where(ValidationRun.id == self._id).with_for_update()
            ).scalar_one()
            yield session, run

    def run(self) -> None:
        with self._step() as (session, run):
            if is_terminal(run.status):
                return
            if run.status is ValidationStatus.RUNNING:
                # A previous worker died part-way. Results of two runs must not be mixed.
                finish(session, run, ValidationStatus.ERROR, "interrupted; start a new validation")
                return
            check_transition(run.status, ValidationStatus.RUNNING)
            run.status = ValidationStatus.RUNNING
            run.isolation = ISOLATION
            files = [(f.path, f.role, f.base_sha256, f.new_content) for f in run.patch.files]
            expected_failure = run.patch.expected_failure or ""

        try:
            base = {path: self._env.read_file(path) for path in self._env.list_files()}
        except ToolError as exc:
            self._finish(ValidationStatus.ERROR, f"cannot read the base source: {exc}")
            return
        for path, role, base_sha, _ in files:
            current = base.get(path)
            if role == "source" and (current is None or sha256(current) != base_sha):
                self._finish(ValidationStatus.ERROR, f"{path} changed since the patch was prepared")
                return
            if role == "regression_test" and current is not None:
                self._finish(ValidationStatus.ERROR, f"{path} already exists in the base source")
                return

        tests = {path: content for path, role, _, content in files if role == "regression_test"}
        fix = {path: content for path, role, _, content in files if role == "source"}
        phases = (
            Phase("regression_without_fix", False, tuple(tests), "failed"),
            Phase("regression_with_fix", True, tuple(tests), "passed"),
            Phase("full_suite_with_fix", True, ("tests",), "passed"),
        )
        for seq, phase in enumerate(phases, 1):
            workspace = {**base, **tests, **(fix if phase.with_fix else {})}
            try:
                result = self._sandbox.run(workspace, phase.targets)
            except SandboxError as exc:
                self._finish(ValidationStatus.ERROR, str(exc))
                return
            problem = self._problem(phase, result, expected_failure)
            self._record(seq, phase, result, problem is None)
            if not result.cleanup_ok:
                self._finish(
                    ValidationStatus.ERROR,
                    "the sandbox container could not be removed; results are kept but not trusted",
                )
                return
            if problem:
                self._finish(ValidationStatus.FAILED, problem)
                return
        self._finish(
            ValidationStatus.PASSED,
            "The regression test failed without the fix for the expected reason and passed with"
            " it, and the existing suite passed. This does not prove that the fix is complete.",
        )

    @staticmethod
    def _problem(phase: Phase, result: SandboxResult, expected_failure: str) -> str | None:
        if result.outcome != phase.expected:
            return f"{phase.name}: expected '{phase.expected}' but the run {result.outcome}"
        if phase.expected == "failed" and expected_failure not in result.output:
            return f"{phase.name}: the test failed, but not with the expected message"
        return None

    def _record(self, seq: int, phase: Phase, result: SandboxResult, met: bool) -> None:
        with self._step() as (session, run):
            run.patch_applied = run.patch_applied or phase.with_fix
            run.cleanup_ok = result.cleanup_ok
            session.add(
                TestRun(
                    validation_id=self._id,
                    seq=seq,
                    phase=phase.name,
                    command=f"pytest {' '.join(phase.targets)}",
                    outcome=result.outcome,
                    expected=phase.expected,
                    met_expectation=met,
                    exit_code=result.exit_code,
                    tests_passed=result.tests_passed,
                    tests_failed=result.tests_failed,
                    duration_ms=result.duration_ms,
                    output=result.output,
                )
            )

    def _finish(self, status: ValidationStatus, detail: str) -> None:
        with self._step() as (session, run):
            finish(session, run, status, detail)


def finish(session: Session, run: ValidationRun, status: ValidationStatus, detail: str) -> None:
    if is_terminal(run.status):
        return
    check_transition(run.status, status)
    run.status = status
    run.detail = detail
    run.finished_at = datetime.now(UTC)
    audit.record(
        session,
        run.patch.investigation.incident.project_id,
        "validator",
        f"validation.{status}",
        "patch",
        run.patch_id,
        validation_id=str(run.id),
        sha256=run.patch_sha256,
    )
