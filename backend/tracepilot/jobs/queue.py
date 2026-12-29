"""Postgres-backed job queue.

Jobs are inserted in the same transaction as the row they act on, so there is no window in which
one exists without the other. A lease (with a token rotated on every claim) lets another worker
take over after a crash while fencing off the original one. See ADR 0002.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select, true, update
from sqlalchemy.orm import Session

from tracepilot.config import get_settings
from tracepilot.enums import JobKind, JobStatus
from tracepilot.logs import correlation_id
from tracepilot.models import Job


class LeaseLost(Exception):
    """Another worker owns this job now; the current one must stop writing."""


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    kind: JobKind
    subject_id: uuid.UUID
    lease_token: uuid.UUID
    attempts: int
    max_attempts: int
    correlation_id: str
    exhausted: bool


def enqueue(session: Session, kind: JobKind, subject_id: uuid.UUID) -> Job:
    job = Job(
        kind=kind,
        subject_id=subject_id,
        correlation_id=correlation_id.get(),
        max_attempts=get_settings().job_max_attempts,
    )
    session.add(job)
    return job


def claim(
    session: Session, kinds: Sequence[JobKind], subject_id: uuid.UUID | None = None
) -> ClaimedJob | None:
    """Claim a due job, or one whose lease expired.

    A job whose lease expired on its last attempt is returned with `exhausted=True`, so that the
    worker can fail the subject instead of leaving it in progress for ever.
    """
    now = func.clock_timestamp()
    only = Job.subject_id == subject_id if subject_id else true()
    job = session.scalar(
        select(Job)
        .where(
            Job.kind.in_(kinds),
            only,
            or_(
                (Job.status == JobStatus.QUEUED) & (Job.run_after <= now),
                (Job.status == JobStatus.RUNNING) & (Job.lease_expires_at < now),
            ),
        )
        .order_by(Job.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    exhausted = job.attempts >= job.max_attempts
    job.status = JobStatus.RUNNING
    job.lease_token = uuid.uuid4()
    job.lease_expires_at = now + timedelta(seconds=get_settings().job_lease_seconds)
    if not exhausted:
        job.attempts += 1
    return ClaimedJob(
        job.id,
        job.kind,
        job.subject_id,
        job.lease_token,
        job.attempts,
        job.max_attempts,
        job.correlation_id,
        exhausted,
    )


def assert_lease(session: Session, job: ClaimedJob) -> None:
    """Lock the job row and prove this worker still owns it. Call first in every write."""
    owned = session.scalar(
        select(Job.id)
        .where(
            Job.id == job.id, Job.lease_token == job.lease_token, Job.status == JobStatus.RUNNING
        )
        .with_for_update()
    )
    if owned is None:
        raise LeaseLost(str(job.id))


def _update_owned(session: Session, job: ClaimedJob, **values: object) -> bool:
    updated = session.execute(
        update(Job)
        .where(
            Job.id == job.id, Job.lease_token == job.lease_token, Job.status == JobStatus.RUNNING
        )
        .values(**values)
        .returning(Job.id)
    )
    return updated.first() is not None


def heartbeat(session: Session, job: ClaimedJob) -> bool:
    lease = timedelta(seconds=get_settings().job_lease_seconds)
    return _update_owned(session, job, lease_expires_at=func.clock_timestamp() + lease)


def complete(session: Session, job: ClaimedJob) -> bool:
    return _update_owned(session, job, status=JobStatus.SUCCEEDED, lease_expires_at=None)


def retry_later(session: Session, job: ClaimedJob, error: str) -> bool:
    delay = timedelta(seconds=2.0**job.attempts)
    return _update_owned(
        session,
        job,
        status=JobStatus.QUEUED,
        run_after=func.clock_timestamp() + delay,
        lease_expires_at=None,
        last_error=error,
    )


def bury(session: Session, job: ClaimedJob, error: str) -> bool:
    return _update_owned(
        session, job, status=JobStatus.DEAD, lease_expires_at=None, last_error=error
    )
