"""Existing FreightFlow suite. It passes on the current code."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from freightflow import payments
from freightflow.app import create_app
from freightflow.config import Settings
from freightflow.payments import PaymentClient, PaymentError
from freightflow.telemetry import Telemetry


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch):
    """Replace the network with an in-process gateway whose behaviour a test can change."""
    state = {"status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(state["status"], json={"authorization_id": "auth_1"})

    real_client = httpx.AsyncClient

    def fake_client(**kwargs):
        return real_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(payments.httpx, "AsyncClient", fake_client)
    return state


def test_books_a_shipment(gateway):
    client = TestClient(create_app(Settings()))
    response = client.post("/shipments", json={"destination": "Hamburg", "amount_cents": 1200})
    assert response.status_code == 201
    shipment = client.get(f"/shipments/{response.json()['id']}")
    assert shipment.json()["destination"] == "Hamburg"


def test_gateway_error_is_reported_as_unavailable(gateway):
    gateway["status"] = 500
    client = TestClient(create_app(Settings()))
    response = client.post("/shipments", json={"destination": "Hamburg", "amount_cents": 1200})
    assert response.status_code == 503


def test_rejects_non_positive_amount(gateway):
    client = TestClient(create_app(Settings()))
    response = client.post("/shipments", json={"destination": "Hamburg", "amount_cents": 0})
    assert response.status_code == 422


def test_unknown_shipment_is_404(gateway):
    assert TestClient(create_app(Settings())).get("/shipments/nope").status_code == 404


def test_delivery_event_credits_carrier(gateway):
    client = TestClient(create_app(Settings()))
    body = {"event_id": "evt_1", "carrier": "acme", "amount_cents": 500}
    assert client.post("/events/delivery", json=body).json()["balance_cents"] == 500


def test_payment_client_wraps_http_errors(gateway):
    gateway["status"] = 502
    client = PaymentClient(Settings(), Telemetry("test"))
    with pytest.raises(PaymentError):
        asyncio.run(client.authorize("shp_1", 100))
