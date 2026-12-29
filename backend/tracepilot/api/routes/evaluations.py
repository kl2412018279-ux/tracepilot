import uuid

from fastapi import APIRouter
from sqlalchemy import func, select

from tracepilot.api import schemas
from tracepilot.api.deps import LimitDep, OffsetDep, PrincipalDep, SessionDep
from tracepilot.api.schemas import EvaluationDetail, EvaluationSummary
from tracepilot.auth import Permission, Principal
from tracepilot.errors import NotFound
from tracepilot.evals.runner import export
from tracepilot.evals.scoring import compare
from tracepilot.models import EvaluationRun

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


def _load(session: SessionDep, who: Principal, run_id: uuid.UUID) -> EvaluationRun:
    run = session.get(EvaluationRun, run_id)
    if run is None:
        raise NotFound("resource not found")
    who.require(run.project_id, Permission.READ)
    return run


@router.get("")
def list_evaluations(
    session: SessionDep, who: PrincipalDep, limit: LimitDep = 25, offset: OffsetDep = 0
) -> schemas.Page[EvaluationSummary]:
    """Runs are started from the command line, because a real provider costs money."""
    query = select(EvaluationRun).where(EvaluationRun.project_id.in_(who.project_ids))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(EvaluationRun.created_at.desc()).limit(limit).offset(offset)
    )
    return schemas.Page(
        items=[EvaluationSummary.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{run_id}")
def get_evaluation(run_id: uuid.UUID, session: SessionDep, who: PrincipalDep) -> EvaluationDetail:
    return EvaluationDetail.model_validate(_load(session, who, run_id))


@router.get("/{run_id}/comparison")
def compare_evaluations(
    run_id: uuid.UUID, baseline: uuid.UUID, session: SessionDep, who: PrincipalDep
) -> schemas.ComparisonOut:
    result = compare(export(_load(session, who, baseline)), export(_load(session, who, run_id)))
    return schemas.ComparisonOut(baseline_id=baseline, candidate_id=run_id, **result)
