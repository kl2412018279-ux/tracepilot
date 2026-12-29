"""HTTP interface of the shipment API."""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from freightflow.config import Settings
from freightflow.payments import PaymentClient, PaymentError
from freightflow.settlements import SettlementHandler
from freightflow.shipments import ShipmentService
from freightflow.telemetry import Telemetry, current_trace_id


class BookShipment(BaseModel):
    destination: str = Field(min_length=1, max_length=100)
    amount_cents: int = Field(gt=0, le=10_000_000)


class DeliveryEvent(BaseModel):
    event_id: str = Field(min_length=1, max_length=64)
    carrier: str = Field(min_length=1, max_length=64)
    amount_cents: int = Field(gt=0, le=10_000_000)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    telemetry = Telemetry("shipment-api")
    shipments = ShipmentService(PaymentClient(settings, telemetry))
    settlements = SettlementHandler(telemetry)
    app = FastAPI(title="FreightFlow (synthetic demo service)")

    @app.middleware("http")
    async def trace_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path.startswith("/internal"):
            return await call_next(request)
        trace_id = uuid.uuid4().hex
        token = current_trace_id.set(trace_id)
        try:
            name = f"{request.method} {request.url.path}"
            with telemetry.span(name, "server") as span:
                response = await call_next(request)
                span["attributes"]["http_status"] = response.status_code
                if response.status_code >= 500:
                    span["status"] = "error"
            response.headers["x-trace-id"] = trace_id
            return response
        finally:
            current_trace_id.reset(token)

    @app.post("/shipments", status_code=201)
    async def book_shipment(body: BookShipment) -> dict[str, Any]:
        try:
            shipment = await asyncio.wait_for(
                shipments.book(body.destination, body.amount_cents),
                timeout=settings.request_deadline_seconds,
            )
        except TimeoutError:
            telemetry.log(
                "ERROR",
                "request deadline exceeded while booking shipment",
                deadline_ms=int(settings.request_deadline_seconds * 1000),
                waiting_on="payment-gateway",
            )
            raise HTTPException(504, "request deadline exceeded") from None
        except PaymentError as exc:
            telemetry.log("WARNING", "payment unavailable", reason=str(exc))
            raise HTTPException(503, "payment unavailable, please retry") from exc
        telemetry.log("INFO", "shipment booked", shipment_id=shipment.id)
        return {"id": shipment.id, "status": shipment.status}

    @app.get("/shipments/{shipment_id}")
    def get_shipment(shipment_id: str) -> dict[str, Any]:
        shipment = shipments.get(shipment_id)
        if shipment is None:
            raise HTTPException(404, "shipment not found")
        return {"id": shipment.id, "status": shipment.status, "destination": shipment.destination}

    @app.post("/events/delivery")
    def delivery_event(body: DeliveryEvent) -> dict[str, Any]:
        balance = settlements.handle_delivery(body.event_id, body.carrier, body.amount_cents)
        return {"carrier": body.carrier, "balance_cents": balance}

    @app.get("/internal/health")
    def health() -> dict[str, Any]:
        return {"service": telemetry.service, "status": "ok"}

    @app.get("/internal/logs")
    def logs(
        since: str,
        until: str,
        min_level: str = Query("DEBUG", pattern="^(DEBUG|INFO|WARNING|ERROR)$"),
        query: str = "",
        limit: int = Query(50, ge=1, le=200),
    ) -> list[dict[str, Any]]:
        return telemetry.search_logs(since, until, min_level, query, limit)

    @app.get("/internal/traces/{trace_id}")
    def trace(trace_id: str) -> list[dict[str, Any]]:
        return telemetry.trace(trace_id)

    @app.get("/internal/metrics")
    def metrics(since: str, until: str) -> dict[str, Any]:
        return telemetry.metrics(since, until)

    return app
