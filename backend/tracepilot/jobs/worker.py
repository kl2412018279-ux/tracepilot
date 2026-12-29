"""Worker process: claims jobs, keeps their lease alive and maps crashes to failed states."""

import argparse
import logging
import signal
import threading
import types
from collections.abc import Sequence

from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.config import Settings, get_settings
from tracepilot.enums import FailureCategory, JobKind, ValidationStatus
from tracepilot.errors import Conflict
from tracepilot.investigation import lifecycle
from tracepilot.investigation.engine import InvestigationEngine
from tracepilot.jobs import queue
from tracepilot.jobs.queue import ClaimedJob, LeaseLost
from tracepilot.logs import configure_logging, correlation_id
from tracepilot.models import Investigation, PatchProposal, ValidationRun
from tracepilot.patching import validate
from tracepilot.patching.generate import PatchGenerator, fail_patch
from tracepilot.patching.sandbox import DockerSandbox, Sandbox
from tracepilot.providers.base import ModelProvider
from tracepilot.providers.factory import build_provider
from tracepilot.states import is_terminal
from tracepilot.tools.environment import environment_for

logger = logging.getLogger("tracepilot.worker")


class ProviderChanged(Exception):
    """Running would use another model than the one that was requested and recorded."""


class Worker:
    def __init__(
        self,
        kinds: Sequence[JobKind],
        settings: Settings | None = None,
        *,
        provider: ModelProvider | None = None,
        sandbox: Sandbox | None = None,
    ) -> None:
        self._kinds = kinds
        self._settings = settings or get_settings()
        self._provider = provider
        self._sandbox = sandbox
        self._stop = threading.Event()

    def stop(self, *_: object) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        logger.info("worker started", extra={"kinds": list(self._kinds)})
        while not self._stop.is_set():
            try:
                worked = self.run_once()
            except Exception:
                logger.exception("polling failed")
                worked = False
            if not worked:
                self._stop.wait(self._settings.job_poll_seconds)
        logger.info("worker stopped")

    def run_once(self) -> bool:
        """Process one job if there is any."""
        with db.transaction() as session:
            job = queue.claim(session, self._kinds)
        if job is None:
            return False
        self.process(job)
        return True

    def process(self, job: ClaimedJob) -> None:
        token = correlation_id.set(job.correlation_id)
        extra = {"job_id": job.id, "kind": job.kind, "subject_id": job.subject_id}
        try:
            if job.exhausted:
                self._give_up(job, FailureCategory.WORKER_LOST, "the worker stopped repeatedly")
                return
            logger.info("job started", extra={**extra, "attempt": job.attempts})
            with _Heartbeat(job, self._settings.job_lease_seconds / 3):
                self._dispatch(job)
            with db.transaction() as session:
                queue.complete(session, job)
            logger.info("job finished", extra=extra)
        except ProviderChanged as exc:
            self._give_up(job, FailureCategory.PROVIDER_NOT_CONFIGURED, str(exc))
        except LeaseLost:
            logger.warning("lease lost; another worker owns this job", extra=extra)
        except Exception as exc:
            logger.exception("job crashed", extra=extra)
            self._crashed(job, type(exc).__name__)
        finally:
            correlation_id.reset(token)

    def _dispatch(self, job: ClaimedJob) -> None:
        settings = self._settings
        with db.transaction() as session:
            if job.kind is JobKind.INVESTIGATION:
                investigation = session.get_one(Investigation, job.subject_id)
                requested = (investigation.provider, investigation.model)
            elif job.kind is JobKind.PATCH_GENERATION:
                patch = session.get_one(PatchProposal, job.subject_id)
                investigation, requested = patch.investigation, (patch.provider, patch.model)
            else:
                run = session.get_one(ValidationRun, job.subject_id)
                investigation, requested = run.patch.investigation, None
            environment = environment_for(investigation.incident, settings)
        if requested is None:
            if settings.validation_mode != "docker":
                raise RuntimeError("validation job received while validation is disabled")
            sandbox = self._sandbox or DockerSandbox(
                settings.sandbox_image, settings.sandbox_timeout_seconds
            )
            validate.PatchValidator(job, sandbox, environment).run()
            return
        provider = self._provider or self._build(*requested)
        if job.kind is JobKind.INVESTIGATION:
            InvestigationEngine(job, provider, environment, settings).run()
        else:
            PatchGenerator(job, provider, environment, settings).run()

    def _build(self, name: str, model: str) -> ModelProvider:
        try:
            provider = build_provider(name, self._settings)
        except Conflict as exc:
            raise ProviderChanged(exc.message) from exc
        if provider.model != model:
            raise ProviderChanged(f"{model} was requested but the worker uses {provider.model}")
        return provider

    def _crashed(self, job: ClaimedJob, error: str) -> None:
        if job.attempts >= job.max_attempts:
            self._give_up(job, FailureCategory.INTERNAL_ERROR, f"unexpected {error}")
            return
        with db.transaction() as session:
            queue.retry_later(session, job, error)

    def _give_up(self, job: ClaimedJob, category: FailureCategory, detail: str) -> None:
        """Bury the job and fail its subject together, so that nothing stays in progress."""
        with db.transaction() as session:
            if queue.bury(session, job, detail):
                _fail_subject(session, job, category, detail)


def _fail_subject(
    session: Session, job: ClaimedJob, category: FailureCategory, detail: str
) -> None:
    if job.kind is JobKind.INVESTIGATION:
        investigation = lifecycle.lock(session, job.subject_id)
        if not is_terminal(investigation.status):
            lifecycle.fail(session, investigation, category, detail)
    elif job.kind is JobKind.PATCH_GENERATION:
        fail_patch(session, session.get_one(PatchProposal, job.subject_id), category, detail)
    else:
        run = session.get_one(ValidationRun, job.subject_id)
        validate.finish(session, run, ValidationStatus.ERROR, f"{category}: {detail}")


class _Heartbeat:
    """Extends the lease from a thread while the job runs."""

    def __init__(self, job: ClaimedJob, interval: float) -> None:
        self._job = job
        self._interval = interval
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._beat, daemon=True)

    def __enter__(self) -> None:
        self._thread.start()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: types.TracebackType | None,
    ) -> None:
        self._done.set()
        self._thread.join()

    def _beat(self) -> None:
        while not self._done.wait(self._interval):
            try:
                with db.transaction() as session:
                    if not queue.heartbeat(session, self._job):
                        return
            except Exception:
                logger.warning("heartbeat failed", exc_info=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a TracePilot worker")
    parser.add_argument(
        "--kinds",
        nargs="+",
        type=JobKind,
        default=[JobKind.INVESTIGATION, JobKind.PATCH_GENERATION],
        choices=list(JobKind),
    )
    arguments = parser.parse_args()
    configure_logging(get_settings().log_level)
    worker = Worker(arguments.kinds)
    signal.signal(signal.SIGTERM, worker.stop)
    signal.signal(signal.SIGINT, worker.stop)
    worker.run_forever()


if __name__ == "__main__":
    main()
