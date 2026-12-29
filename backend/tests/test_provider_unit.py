"""The Anthropic adapter against a controlled HTTP transport. No live API call is made."""

import json

import httpx2
import pytest

from tracepilot.config import Settings
from tracepilot.enums import FailureCategory
from tracepilot.investigation.contracts import Findings
from tracepilot.patching.contracts import PatchDraft
from tracepilot.providers.anthropic import AnthropicProvider, strict_schema
from tracepilot.providers.base import ModelRequest, ProviderError, ToolDefinition
from tracepilot.tools.registry import TOOLS

REQUEST = ModelRequest(
    "system",
    '{"incident": {}}',
    [ToolDefinition("submit_findings", "Finish", Findings.model_json_schema())],
    1000,
    5,
)


def provider(handler):
    return AnthropicProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://provider.invalid",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def message(content, stop_reason="tool_use"):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "test-model",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 7},
    }


CALL = {"type": "tool_use", "id": "toolu_1", "name": "submit_findings", "input": {"a": 1}}


def test_request_and_response_mapping():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.read()), auth=request.headers["authorization"])
        return httpx2.Response(200, json=message([{"type": "text", "text": "hm"}, CALL]))

    response = provider(handler).complete(REQUEST)
    assert [(c.name, c.arguments) for c in response.tool_calls] == [("submit_findings", {"a": 1})]
    assert response.usage.input_tokens == 17
    assert response.usage.output_tokens == 5
    assert seen["auth"] == "Bearer test-key"
    assert seen["system"] == "system"
    assert seen["messages"] == [{"role": "user", "content": REQUEST.context}]
    assert seen["max_tokens"] == 1000
    assert seen["tools"][0]["strict"] is True


@pytest.mark.parametrize(
    ("stop_reason", "stop"),
    [("max_tokens", "limit"), ("schema_enforcement_failed", "invalid"), ("pause_turn", "invalid")],
)
def test_tool_calls_of_incomplete_responses_are_discarded(stop_reason, stop):
    body = message([CALL], stop_reason)
    response = provider(lambda _: httpx2.Response(200, json=body)).complete(REQUEST)
    assert response.tool_calls == []
    assert response.stop == stop
    assert response.usage.output_tokens == 5


def test_refusal_is_a_provider_error_that_keeps_usage():
    with pytest.raises(ProviderError) as caught:
        provider(lambda _: httpx2.Response(200, json=message([], "refusal"))).complete(REQUEST)
    assert caught.value.category is FailureCategory.PROVIDER_REFUSED
    assert caught.value.usage.input_tokens == 17


@pytest.mark.parametrize(
    ("status", "category", "retryable"),
    [
        (400, FailureCategory.PROVIDER_REJECTED, False),
        (401, FailureCategory.PROVIDER_REJECTED, False),
        (429, FailureCategory.PROVIDER_RATE_LIMITED, True),
        (500, FailureCategory.PROVIDER_UNAVAILABLE, True),
        (529, FailureCategory.PROVIDER_UNAVAILABLE, True),
    ],
)
def test_http_errors_are_classified_and_not_retried_by_the_sdk(status, category, retryable):
    requests = []

    def handler(request):
        requests.append(request)
        body = {"type": "error", "error": {"type": "x", "message": "echo: secret prompt"}}
        return httpx2.Response(status, json=body, headers={"retry-after": "3"})

    with pytest.raises(ProviderError) as caught:
        provider(handler).complete(REQUEST)
    assert (caught.value.category, caught.value.retryable) == (category, retryable)
    assert "secret prompt" not in str(caught.value)
    assert len(requests) == 1
    if status == 429:
        assert caught.value.retry_after == 3


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (httpx2.ReadTimeout("slow"), FailureCategory.PROVIDER_TIMEOUT),
        (httpx2.ConnectError("down"), FailureCategory.PROVIDER_UNAVAILABLE),
    ],
)
def test_network_errors(error, category):
    def handler(_):
        raise error

    with pytest.raises(ProviderError) as caught:
        provider(handler).complete(REQUEST)
    assert caught.value.category is category
    assert caught.value.retryable


def test_schemas_only_use_supported_keywords():
    allowed = {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "const",
        "anyOf",
        "$ref",
        "$defs",
        "description",
    }

    def check(schema):
        assert set(schema) <= allowed, set(schema) - allowed
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False
            assert set(schema["required"]) == set(schema["properties"])
        for group in ("properties", "$defs"):
            for child in schema.get(group, {}).values():
                check(child)
        for child in schema.get("anyOf", []):
            check(child)
        if "items" in schema:
            check(schema["items"])

    for model in (Findings, PatchDraft, *(t.arguments for t in TOOLS.values())):
        check(strict_schema(model.model_json_schema()))


def test_schema_filter_keeps_properties_named_like_keywords():
    schema = strict_schema(Findings.model_json_schema())
    assert "title" in schema["$defs"]["HypothesisDraft"]["properties"]


def test_empty_credentials_do_not_count_as_configured(monkeypatch):
    monkeypatch.setenv("TRACEPILOT_ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("TRACEPILOT_ANTHROPIC_MODEL", "some-model")
    assert Settings().anthropic_api_key is None
