"""The demo journeys, through HTTP, Postgres, the worker and the real FreightFlow processes."""

import pytest


@pytest.fixture
def live(settings, freightflow):
    settings.freightflow_url = freightflow["freightflow_url"]
    settings.gateway_url = freightflow["gateway_url"]


def investigate(api, run_jobs, scenario):
    incident = api.post(f"/demo/scenarios/{scenario}/trigger", status=201)
    started = api.post(f"/incidents/{incident['id']}/investigations", {}, status=202)
    assert started["status"] == "received"
    assert run_jobs() == 1
    return api.get(f"/investigations/{started['id']}")


def test_timeout_incident_is_diagnosed_from_real_telemetry(live, responder, run_jobs):
    trace = investigate(responder, run_jobs, "payment-timeout")

    assert trace["incident"]["is_synthetic"] is True
    assert "5 of 5 shipment bookings failed" in trace["incident"]["description"]
    assert trace["status"] == "hypothesis_formed"
    [hypothesis] = trace["hypotheses"]
    assert hypothesis["category"] == "missing_timeout"
    assert hypothesis["code_location"]["path"] == "freightflow/payments.py"
    evidence = {e["ref"]: e for e in trace["evidence"]}
    for observation in hypothesis["supporting"]:
        assert observation["quote"] in evidence[observation["evidence_id"]]["content"]
    # The symptom was logged by FreightFlow itself, not seeded.
    assert any("request deadline exceeded" in e["content"] for e in trace["evidence"])
    assert hypothesis["missing_information"]

    statuses = [e["to_status"] for e in trace["events"] if e["to_status"]]
    assert statuses[0] == "received"
    assert statuses[-1] == "hypothesis_formed"
    assert [e["seq"] for e in trace["events"]] == list(range(1, len(trace["events"]) + 1))
    assert {t["tool"] for t in trace["tool_executions"]} >= {
        "search_logs",
        "get_trace",
        "read_source_file",
    }
    # Rules use no tokens. That must read as "not reported", never as zero.
    assert trace["usage"]["calls"] > 0
    assert trace["usage"]["input_tokens"] is None
    assert trace["usage"]["cost_usd"] is None


def test_duplicate_event_is_diagnosed(live, responder, run_jobs):
    trace = investigate(responder, run_jobs, "duplicate-settlement")
    assert trace["hypotheses"][0]["category"] == "duplicate_processing"
    assert trace["hypotheses"][0]["code_location"]["path"] == "freightflow/settlements.py"


def test_healthy_window_leads_to_abstention(live, responder, run_jobs):
    trace = investigate(responder, run_jobs, "unexplained-slowness")
    assert trace["status"] == "insufficient_evidence"
    assert trace["hypotheses"] == []
    assert trace["missing_information"]


def test_unreachable_demo_is_reported_as_an_upstream_error(responder):
    error = responder.post("/demo/scenarios/payment-timeout/trigger", status=502)
    assert error["error"]["code"] == "demo_unavailable"
    assert responder.get("/incidents")["total"] == 0
