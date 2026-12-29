"""Drives FreightFlow into reproducible failures. Everything here is synthetic."""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot.api.schemas import IncidentCreate
from tracepilot.auth import Permission, Principal
from tracepilot.config import Settings
from tracepilot.demo.seed import DEMO_PROJECT
from tracepilot.enums import Severity
from tracepilot.errors import NotFound, UpstreamUnavailable
from tracepilot.models import Incident, Project
from tracepilot.services import incidents

# The gateway's fault setting is global, so scenario runs in this process take turns.
_exclusive = threading.Lock()


def _book(settings: Settings, count: int) -> list[int]:
    def one(_: int) -> int:
        body = {"destination": "Hamburg", "amount_cents": 12_500}
        return httpx.post(
            f"{settings.freightflow_url}/shipments", json=body, timeout=10
        ).status_code

    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(one, range(count)))


def _set_gateway_delay(settings: Settings, seconds: float) -> None:
    url = f"{settings.gateway_url}/internal/fault"
    httpx.put(url, json={"delay_seconds": seconds}, timeout=5).raise_for_status()


def _slow_gateway(settings: Settings) -> str:
    _set_gateway_delay(settings, 3.0)
    try:
        statuses = _book(settings, 5)
    finally:
        _set_gateway_delay(settings, 0.0)
    failed = sum(s >= 500 for s in statuses)
    return f"{failed} of {len(statuses)} shipment bookings failed with a server error."


def _repeated_delivery(settings: Settings) -> str:
    event = {
        "event_id": f"evt_{uuid.uuid4().hex[:8]}",
        "carrier": f"carrier-{uuid.uuid4().hex[:4]}",
        "amount_cents": 4_200,
    }
    url = f"{settings.freightflow_url}/events/delivery"
    for _ in range(2):
        response = httpx.post(url, json=event, timeout=5)
        response.raise_for_status()
    balance = response.json()["balance_cents"]
    return (
        f"Reconciliation: {event['carrier']} has a balance of {balance} cents after one delivery"
        f" worth {event['amount_cents']} cents."
    )


def _healthy_traffic(settings: Settings) -> str:
    _book(settings, 3)
    return "A customer reported that booking felt slow this morning. No alert fired."


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    description: str
    severity: Severity
    run: Callable[[Settings], str]


SCENARIOS = {
    s.id: s
    for s in (
        Scenario(
            "payment-timeout",
            "Shipment bookings fail with 504",
            "The payment gateway answers slowly and bookings hit the request deadline.",
            Severity.HIGH,
            _slow_gateway,
        ),
        Scenario(
            "duplicate-settlement",
            "Carrier credited twice for one delivery",
            "The same delivery event arrives twice and both deliveries take effect.",
            Severity.HIGH,
            _repeated_delivery,
        ),
        Scenario(
            "unexplained-slowness",
            "Customer reports slow booking",
            "Nothing is wrong in the incident window. The right result is to abstain.",
            Severity.LOW,
            _healthy_traffic,
        ),
    )
}


def trigger(session: Session, who: Principal, scenario: Scenario, settings: Settings) -> Incident:
    project = session.scalar(select(Project).where(Project.slug == DEMO_PROJECT))
    if project is None:
        raise NotFound("the demo project has not been seeded")
    # Authorize before causing any side effect in the demo application.
    who.require(project.id, Permission.MANAGE_INCIDENTS)
    with _exclusive:
        started = datetime.now(UTC)
        try:
            observed = scenario.run(settings)
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(
                "the FreightFlow demo services are not reachable", "demo_unavailable"
            ) from exc
        ended = datetime.now(UTC) + timedelta(milliseconds=1)
    body = IncidentCreate(
        project=DEMO_PROJECT,
        service="shipment-api",
        title=scenario.title,
        description=observed,
        severity=scenario.severity,
        window_start=started,
        window_end=ended,
    )
    return incidents.create(session, who, body)[0]
