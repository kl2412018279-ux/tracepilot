from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from tests.conftest import Api, incident_body
from tracepilot import db
from tracepilot.auth import hash_token
from tracepilot.enums import Role
from tracepilot.models import AuditEvent, Incident, Membership, Project, Service, User


@pytest.fixture
def outsider(client):
    """A reviewer in a different project."""
    with db.transaction() as session:
        project = Project(slug="other", name="Other")
        user = User(name="Outsider", token_hash=hash_token("outsider-token"))
        session.add_all([project, user])
        session.flush()
        session.add(Service(project_id=project.id, name="secret-service"))
        session.add(Membership(user_id=user.id, project_id=project.id, role=Role.REVIEWER))
    return Api(client, "outsider-token")


def test_health_and_readiness(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_metrics_reflect_database_state(client, responder):
    incident = responder.post("/incidents", incident_body(), status=201)
    responder.post(f"/incidents/{incident['id']}/investigations", {}, status=202)
    body = client.get("/metrics").text
    assert 'tracepilot_jobs{kind="investigation",status="queued"} 1.0' in body
    assert 'method="POST",route="/incidents",status="201"' in body


def test_requests_need_a_valid_token(client):
    assert client.get("/api/v1/incidents").status_code == 401
    bad = client.get("/api/v1/incidents", headers={"Authorization": "Bearer wrong"})
    assert bad.json()["error"]["code"] == "unauthenticated"


def test_incident_is_persisted_listed_and_filtered(responder):
    created = responder.post("/incidents", incident_body(), status=201)
    responder.post("/incidents", incident_body(title="100% CPU", severity="low"), status=201)
    assert responder.get(f"/incidents/{created['id']}")["title"] == "Bookings time out"
    assert responder.get("/incidents")["total"] == 2
    assert responder.get("/incidents", search="time out")["total"] == 1
    # LIKE wildcards in a search are literal characters.
    assert responder.get("/incidents", search="%")["total"] == 1
    assert responder.get("/incidents", severity="low")["items"][0]["title"] == "100% CPU"
    page = responder.get("/incidents", limit=1, offset=1)
    assert page["total"] == 2
    assert len(page["items"]) == 1


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"service": "nope"}, 400),
        ({"project": "nope"}, 404),
        ({"severity": "apocalyptic"}, 422),
        ({"title": ""}, 422),
        ({"title": "bad \0 title"}, 422),
        ({"window_end": "2020-01-01T00:00:00Z"}, 422),
        ({"window_start": "2020-01-01T00:00:00"}, 422),
        ({"is_synthetic": False}, 422),
    ],
)
def test_invalid_incidents_are_rejected(responder, change, status):
    body = responder.post("/incidents", incident_body(**change), status=status)
    assert body["error"]["correlation_id"]


def test_ingestion_is_idempotent(responder):
    body = incident_body(external_id="alert-1")
    first = responder.post("/incidents", body, status=201)
    assert responder.post("/incidents", body, status=200)["id"] == first["id"]
    conflict = responder.post("/incidents", {**body, "title": "Something else"}, status=409)
    assert conflict["error"]["code"] == "external_id_reused"


def test_concurrent_deliveries_create_one_incident(responder):
    body = incident_body(external_id="alert-2")

    def deliver(_):
        return responder._client.post(
            "/api/v1/incidents", headers=responder._headers, json=body
        ).status_code

    with ThreadPoolExecutor(6) as pool:
        statuses = sorted(pool.map(deliver, range(6)))
    assert statuses == [200] * 5 + [201]
    with db.transaction() as session:
        assert len(session.scalars(select(Incident)).all()) == 1


def test_incident_status_follows_its_state_machine(responder):
    path = f"/incidents/{responder.post('/incidents', incident_body(), status=201)['id']}"
    assert responder.patch(path, {"status": "resolved"})["status"] == "resolved"
    error = responder.patch(path, {"status": "acknowledged"}, status=409)
    assert error["error"]["code"] == "invalid_transition"
    with db.transaction() as session:
        actions = session.scalars(select(AuditEvent.action)).all()
    assert actions.count("incident.status_changed") == 1


def test_viewer_can_read_but_not_act(responder, viewer):
    incident = responder.post("/incidents", incident_body(), status=201)
    path = f"/incidents/{incident['id']}"
    assert viewer.get(path)["id"] == incident["id"]
    viewer.post("/incidents", incident_body(), status=403)
    viewer.patch(path, {"status": "resolved"}, status=403)
    viewer.post(f"{path}/investigations", {}, status=403)
    viewer.post("/demo/scenarios/payment-timeout/trigger", status=403)


def test_other_projects_are_invisible(responder, outsider, run_jobs):
    incident = responder.post("/incidents", incident_body(), status=201)
    investigation = responder.post(f"/incidents/{incident['id']}/investigations", {}, status=202)
    outsider.get(f"/incidents/{incident['id']}", status=404)
    outsider.patch(f"/incidents/{incident['id']}", {"status": "resolved"}, status=404)
    outsider.post(f"/incidents/{incident['id']}/investigations", {}, status=404)
    outsider.get(f"/investigations/{investigation['id']}", status=404)
    outsider.post(f"/investigations/{investigation['id']}/cancel", status=404)
    outsider.post(f"/investigations/{investigation['id']}/patches", status=404)
    outsider.post("/incidents", incident_body(), status=404)
    outsider.post("/demo/scenarios/payment-timeout/trigger", status=404)
    assert outsider.get("/incidents")["total"] == 0
    assert outsider.get("/audit-events") == []
    assert outsider.get("/dashboard")["incidents_open"] == 0


def test_only_one_active_investigation_per_incident(responder):
    incident = responder.post("/incidents", incident_body(), status=201)
    path = f"/incidents/{incident['id']}/investigations"
    first = responder.post(path, {}, status=202)
    assert responder.post(path, {}, status=409)["error"]["code"] == "already_active"
    responder.post(f"/investigations/{first['id']}/cancel")
    responder.post(path, {}, status=202)


def test_active_investigations_are_limited_per_project(responder, settings):
    settings.max_active_investigations_per_project = 1
    ids = [responder.post("/incidents", incident_body(), status=201)["id"] for _ in range(2)]
    responder.post(f"/incidents/{ids[0]}/investigations", {}, status=202)
    error = responder.post(f"/incidents/{ids[1]}/investigations", {}, status=409)
    assert error["error"]["code"] == "concurrency_limit"


def test_unconfigured_provider_is_refused_up_front(responder):
    incident = responder.post("/incidents", incident_body(), status=201)
    error = responder.post(
        f"/incidents/{incident['id']}/investigations", {"provider": "anthropic"}, status=409
    )
    assert error["error"]["code"] == "provider_not_configured"


def test_settings_never_contain_credentials(client, responder, settings):
    from pydantic import SecretStr

    settings.anthropic_api_key = SecretStr("sk-secret-value-123456789")
    settings.anthropic_model = "some-model"
    body = responder.get("/settings")
    assert body["providers"][1]["configured"] is True
    assert "sk-secret" not in str(body)
    assert "token" not in " ".join(body)


def test_correlation_id_is_echoed_only_if_well_formed(client):
    ok = client.get("/health", headers={"x-correlation-id": "abc-123"})
    assert ok.headers["x-correlation-id"] == "abc-123"
    bad = client.get("/health", headers={"x-correlation-id": "a b;c"})
    assert bad.headers["x-correlation-id"] != "a b;c"


def test_ollama_needs_a_model_name(responder, settings):
    listed = {p["name"]: p for p in responder.get("/settings")["providers"]}
    assert listed["ollama"]["configured"] is False
    settings.ollama_model = "some-model"
    listed = {p["name"]: p for p in responder.get("/settings")["providers"]}
    assert listed["ollama"] == {
        "name": "ollama",
        "model": "some-model",
        "configured": True,
        "is_default": False,
        "is_ai": True,
    }
