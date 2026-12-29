"""Runs provider calls with bounded retries, budgets and one persisted record per attempt."""

import logging
import random
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tracepilot.enums import FailureCategory, ModelCallStatus
from tracepilot.models import ModelCall
from tracepilot.providers.base import ModelProvider, ModelRequest, ModelResponse, ProviderError

logger = logging.getLogger(__name__)


class BudgetExceeded(Exception):
    pass


class DeadlineExceeded(Exception):
    pass


@dataclass(frozen=True)
class Budget:
    max_model_calls: int
    max_total_tokens: int
    max_cost_usd: float | None


@dataclass(frozen=True)
class Owner:
    """Exactly one of the two is set: what the call is made for."""

    investigation_id: uuid.UUID | None = None
    patch_id: uuid.UUID | None = None


class ModelCaller:
    def __init__(
        self,
        provider: ModelProvider,
        owner: Owner,
        budget: Budget,
        # Opens a transaction that first proves the worker still holds its lease.
        transaction: Callable[[], AbstractContextManager[Session]],
        *,
        prompt_version: str,
        max_attempts: int,
        backoff_seconds: float,
        pricing: tuple[float, float] | None,
        seconds_left: Callable[[], float],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._provider = provider
        self._owner = owner
        self._budget = budget
        self._transaction = transaction
        self._prompt_version = prompt_version
        self._max_attempts = max_attempts
        self._backoff = backoff_seconds
        self._pricing = pricing if provider.billed else None
        self._seconds_left = seconds_left
        self._sleep = sleep

    def call(self, request: ModelRequest) -> tuple[ModelResponse, uuid.UUID]:
        for attempt in range(1, self._max_attempts + 1):
            left = self._seconds_left()
            if left <= 0:
                raise DeadlineExceeded
            call_id = self._begin(attempt)
            timed = ModelRequest(
                request.system,
                request.context,
                request.tools,
                request.max_output_tokens,
                min(request.timeout_seconds, left),
            )
            started = time.perf_counter()
            try:
                response = self._provider.complete(timed)
            except ProviderError as exc:
                self._finish(call_id, started, exc)
                logger.warning(
                    "model call failed", extra={"category": exc.category, "attempt": attempt}
                )
                if not exc.retryable or attempt == self._max_attempts:
                    raise
                delay = exc.retry_after or self._backoff * 2 ** (attempt - 1)
                delay *= 1 + random.random() / 4  # noqa: S311 - jitter, not cryptography
                if delay >= self._seconds_left():
                    raise DeadlineExceeded from exc
                self._sleep(delay)
            else:
                self._finish(call_id, started, response)
                return response, call_id
        raise AssertionError("unreachable")

    def mark_invalid(self, session: Session, call_id: uuid.UUID, detail: str) -> None:
        call = session.get_one(ModelCall, call_id)
        call.status = ModelCallStatus.INVALID_OUTPUT
        call.detail = detail

    def _begin(self, attempt: int) -> uuid.UUID:
        """Check the budget and record the attempt in one transaction, before any money is spent."""
        with self._transaction() as session:
            count, tokens, cost = session.execute(
                select(
                    func.count(),
                    func.coalesce(
                        func.sum(
                            func.coalesce(ModelCall.input_tokens, 0)
                            + func.coalesce(ModelCall.output_tokens, 0)
                        ),
                        0,
                    ),
                    func.coalesce(func.sum(ModelCall.cost_usd), 0.0),
                ).where(
                    ModelCall.investigation_id == self._owner.investigation_id
                    if self._owner.investigation_id
                    else ModelCall.patch_id == self._owner.patch_id
                )
            ).one()
            limit = self._budget
            if count >= limit.max_model_calls:
                raise BudgetExceeded(f"model call limit of {limit.max_model_calls} reached")
            if tokens >= limit.max_total_tokens:
                raise BudgetExceeded(f"token limit of {limit.max_total_tokens} reached ({tokens})")
            if limit.max_cost_usd is not None and cost >= limit.max_cost_usd:
                raise BudgetExceeded(f"cost limit of ${limit.max_cost_usd:.2f} reached")
            call = ModelCall(
                investigation_id=self._owner.investigation_id,
                patch_id=self._owner.patch_id,
                provider=self._provider.name,
                model=self._provider.model,
                prompt_version=self._prompt_version,
                attempt=attempt,
            )
            session.add(call)
            session.flush()
            return call.id

    def _finish(
        self, call_id: uuid.UUID, started: float, result: ModelResponse | ProviderError
    ) -> None:
        with self._transaction() as session:
            call = session.get_one(ModelCall, call_id)
            call.latency_ms = round((time.perf_counter() - started) * 1000)
            call.input_tokens = result.usage.input_tokens
            call.output_tokens = result.usage.output_tokens
            if self._pricing and call.input_tokens is not None and call.output_tokens is not None:
                price_in, price_out = self._pricing
                call.cost_usd = (
                    call.input_tokens * price_in + call.output_tokens * price_out
                ) / 1_000_000
            if isinstance(result, ProviderError):
                call.status = ModelCallStatus.ERROR
                call.error_category = result.category
                call.detail = str(result)
            else:
                call.status = ModelCallStatus.OK


FAILURES: dict[type[Exception], FailureCategory] = {
    BudgetExceeded: FailureCategory.BUDGET_EXCEEDED,
    DeadlineExceeded: FailureCategory.DEADLINE_EXCEEDED,
}
