"""Mock payment gateway with an adjustable response delay. Synthetic; for the local demo only."""

import asyncio
import sys
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "freightflow"))
from freightflow.telemetry import Telemetry  # noqa: E402


class Authorization(BaseModel):
    reference: str
    amount_cents: int


class Fault(BaseModel):
    delay_seconds: float = Field(ge=0, le=10)


def create_app() -> FastAPI:
    app = FastAPI(title="Mock payment gateway (synthetic)")
    telemetry = Telemetry("payment-gateway")
    fault = {"delay_seconds": 0.0}

    @app.post("/authorizations")
    async def authorize(body: Authorization) -> dict[str, str]:
        with telemetry.span("POST /authorizations", "server"):
            await asyncio.sleep(fault["delay_seconds"])
        return {"authorization_id": f"auth_{uuid.uuid4().hex[:8]}"}

    @app.put("/internal/fault")
    def set_fault(body: Fault) -> dict[str, float]:
        fault["delay_seconds"] = body.delay_seconds
        return fault

    @app.get("/internal/health")
    def health() -> dict[str, Any]:
        return {"service": telemetry.service, "status": "ok"}

    @app.get("/internal/logs")
    def logs(
        since: str, until: str, min_level: str = "DEBUG", query: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        return telemetry.search_logs(since, until, min_level, query, limit)

    @app.get("/internal/traces/{trace_id}")
    def trace(trace_id: str) -> list[dict[str, Any]]:
        return telemetry.trace(trace_id)

    @app.get("/internal/metrics")
    def metrics(since: str = Query(), until: str = Query()) -> dict[str, Any]:
        return telemetry.metrics(since, until)

    return app
