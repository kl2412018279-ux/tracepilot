"""Runs evaluation cases through the production engine and stores real investigations."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tracepilot import db
from tracepilot.auth import hash_token
from tracepilot.config import Settings
from tracepilot.demo.seed import EVALUATION_PROJECT, ensure_project
from tracepilot.enums import FailureCategory, JobKind, ModelCallStatus
from tracepilot.evals.dataset import Case, Dataset
from tracepilot.evals.scoring import Scores, aggregate, score_case
from tracepilot.investigation import lifecycle
from tracepilot.jobs import queue
from tracepilot.jobs.worker import Worker
from tracepilot.models import (
    EvaluationResult,
    EvaluationRun,
    Incident,
    Investigation,
    ModelCall,
    Project,
    Service,
    User,
)
from tracepilot.providers.base import ModelProvider
from tracepilot.providers.ollama import OllamaProvider
from tracepilot.providers.prompts import INVESTIGATION_SYSTEM, PROMPT_VERSION

RUNNER = "Evaluation runner"
WINDOW = (datetime(2026, 1, 1, 10, 0, tzinfo=UTC), datetime(2026, 1, 1, 10, 5, tzinfo=UTC))


def _runner_user(session: Session) -> User:
    user = session.scalar(select(User).where(User.name == RUNNER))
    if user is None:
        # A random token that is never shown: nobody can sign in as this user.
        user = User(name=RUNNER, token_hash=hash_token(secrets.token_urlsafe(32)))
        session.add(user)
        session.flush()
    return user


def _create_incident(session: Session, project: Project, case: Case) -> Incident:
    service = session.scalar(
        select(Service).where(Service.project_id == project.id, Service.name == case.service)
    )
    if service is None:
        service = Service(project_id=project.id, name=case.service)
        session.add(service)
        session.flush()
    incident = Incident(
        project_id=project.id,
        service_id=service.id,
        title=case.title,
        description=case.description,
        severity=case.severity,
        is_synthetic=True,
        window_start=WINDOW[0],
        window_end=WINDOW[1],
        snapshot=case.snapshot(),
    )
    session.add(incident)
    session.flush()
    return incident


class CostLimitReached(Exception):
    """The run was stopped. It stays unfinished, so that it never reports metrics."""


def _cost_so_far(session: Session, run_id: uuid.UUID, settings: Settings) -> float:
    """What the run has cost, erring on the high side.

    A call that was cut off reports no usage but may be billed. It counts as the most output it
    could have produced.
    """
    pricing = settings.pricing()
    assert pricing is not None
    calls = (
        select(ModelCall)
        .join(EvaluationResult, EvaluationResult.investigation_id == ModelCall.investigation_id)
        .where(EvaluationResult.run_id == run_id)
        .subquery()
    )
    known = session.scalar(select(func.coalesce(func.sum(calls.c.cost_usd), 0.0))) or 0.0
    cut_off = session.scalar(
        select(func.count())
        .select_from(calls)
        .where(
            calls.c.cost_usd.is_(None),
            (calls.c.status == ModelCallStatus.IN_PROGRESS)
            | calls.c.error_category.in_(
                [FailureCategory.PROVIDER_TIMEOUT, FailureCategory.PROVIDER_UNAVAILABLE]
            ),
        )
    )
    return known + (cut_off or 0) * settings.max_output_tokens * pricing[1] / 1_000_000


def run_evaluation(
    dataset: Dataset,
    provider: ModelProvider,
    settings: Settings,
    max_run_cost_usd: float | None = None,
) -> uuid.UUID:
    if max_run_cost_usd is not None and not provider.billed:
        raise ValueError("this provider is free, so a cost limit could never trigger")
    if max_run_cost_usd is not None and settings.pricing() is None:
        raise ValueError("a cost limit needs both price settings, or it could never trigger")
    with db.transaction() as session:
        project = ensure_project(session, EVALUATION_PROJECT, "Evaluation runs", evaluation=True)
        run = EvaluationRun(
            project_id=project.id,
            provider=provider.name,
            model=provider.model,
            prompt_version=PROMPT_VERSION,
            dataset_version=dataset.version,
            dataset_sha256=dataset.sha256,
            parameters={
                **{name: getattr(settings, name) for name in lifecycle.LIMITS},
                "max_run_cost_usd": max_run_cost_usd,
                "effort": settings.anthropic_effort if provider.name == "anthropic" else None,
                "pricing_usd_per_mtok": settings.pricing() if provider.billed else None,
                **(
                    {"model_digest": provider.digest(), "context_tokens": provider.context_tokens}
                    if isinstance(provider, OllamaProvider)
                    else {}
                ),
                "prompt_sha256": hashlib.sha256(INVESTIGATION_SYSTEM.encode()).hexdigest(),
            },
        )
        session.add(run)
        session.flush()
        run_id = run.id

    worker = Worker([JobKind.INVESTIGATION], settings, provider=provider)
    all_scores: list[Scores] = []
    for case in dataset.cases:
        case_settings = settings
        if max_run_cost_usd is not None:
            with db.transaction() as session:
                left = max_run_cost_usd - _cost_so_far(session, run_id, settings)
            if left <= 0:
                raise CostLimitReached(_stopped(run_id, len(all_scores), dataset, max_run_cost_usd))
            # The engine enforces what is left before each of its calls.
            limit = min(left, settings.max_cost_usd or left)
            case_settings = settings.model_copy(update={"max_cost_usd": limit})
        with db.transaction() as session:
            project = session.scalars(
                select(Project).where(Project.slug == EVALUATION_PROJECT)
            ).one()
            incident = _create_incident(session, project, case)
            user = _runner_user(session)
            investigation = lifecycle.start(
                session, incident, user.id, "evaluation", provider, case_settings
            )
            session.flush()
            # Claimed in the transaction that creates it, so no other worker can take it.
            job = queue.claim(session, [JobKind.INVESTIGATION], investigation.id)
            assert job is not None
        worker.process(job)
        with db.transaction() as session:
            finished = session.get_one(Investigation, investigation.id)
            scores = score_case(case, finished)
            session.add(
                EvaluationResult(
                    run_id=run_id, investigation_id=finished.id, case_id=case.id, scores=scores
                )
            )
            all_scores.append(scores)
            session.flush()
            # A case that was cut short by the run's limit says nothing about the provider.
            if (
                max_run_cost_usd is not None
                and finished.failure_category is FailureCategory.BUDGET_EXCEEDED
                and _cost_so_far(session, run_id, settings) >= max_run_cost_usd
            ):
                stopped = _stopped(run_id, len(all_scores), dataset, max_run_cost_usd)
            else:
                stopped = None
        if stopped:
            raise CostLimitReached(stopped)

    with db.transaction() as session:
        run = session.get_one(EvaluationRun, run_id)
        run.metrics = aggregate(all_scores)
        run.finished_at = datetime.now(UTC)
    return run_id


def _stopped(run_id: uuid.UUID, done: int, dataset: Dataset, limit: float) -> str:
    return (
        f"Stopped at the run's limit of ${limit:.2f} after {done} of {len(dataset.cases)} cases."
        f" Run {run_id} stays unfinished and has no metrics."
    )


def export(run: EvaluationRun) -> dict[str, Any]:
    """Machine-readable form, used for reports, committed baselines and comparisons."""
    return {
        "provider": run.provider,
        "model": run.model,
        "prompt_version": run.prompt_version,
        "dataset_version": run.dataset_version,
        "dataset_sha256": run.dataset_sha256,
        "parameters": run.parameters,
        "started_at": run.created_at.isoformat(),
        "metrics": run.metrics or {},
        "cases": {r.case_id: r.scores for r in run.results},
    }
