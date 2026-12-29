"""The Ollama adapter. The bodies below were recorded from Ollama 0.40.26, except where noted."""

import json

import httpx
import pytest

from tracepilot.enums import FailureCategory
from tracepilot.patching.contracts import PatchDraft
from tracepilot.providers.base import ModelRequest, ProviderError, ToolDefinition
from tracepilot.providers.ollama import OllamaProvider, inline_references

REQUEST = ModelRequest(
    "system",
    '{"incident": {}}',
    [ToolDefinition("submit_patch", "Submit", PatchDraft.model_json_schema())],
    1000,
    5,
)
CALL = {"id": "x", "function": {"index": 0, "name": "get_weather", "arguments": {"city": "Rome"}}}


def provider(handler):
    return OllamaProvider(
        model="some-model",
        base_url="http://ollama.invalid",
        context_tokens=4096,
        transport=httpx.MockTransport(handler),
    )


def body(done_reason="stop", **message):
    return {
        "model": "some-model",
        "message": {"role": "assistant", "content": "", "thinking": "Okay, the", **message},
        "done": True,
        "done_reason": done_reason,
        "prompt_eval_count": 149,
        "prompt_eval_cached_count": 148,
        "eval_count": 126,
    }


def answer(status, content):
    return provider(lambda _: httpx.Response(status, json=content)).complete(REQUEST)


def test_request_and_response_mapping():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.read()), path=request.url.path)
        return httpx.Response(200, json=body(tool_calls=[CALL]))

    response = provider(handler).complete(REQUEST)
    assert [(c.name, c.arguments) for c in response.tool_calls] == [
        ("get_weather", {"city": "Rome"})
    ]
    assert (response.usage.input_tokens, response.usage.output_tokens) == (149, 126)
    assert seen["path"] == "/api/chat"
    assert [m["role"] for m in seen["messages"]] == ["system", "user"]
    assert seen["messages"][1]["content"] == REQUEST.context
    assert seen["options"] == {"num_ctx": 4096, "num_predict": 1000}
    # Without this, Ollama may drop the start of the context, and with it evidence.
    assert seen["truncate"] is False
    assert "$ref" not in json.dumps(seen["tools"])


def test_a_reply_without_a_tool_call_is_passed_on_as_such():
    assert answer(200, body(content="It is sunny.")).tool_calls == []


def test_cut_off_output_is_not_used():
    response = answer(200, body("length", tool_calls=[CALL]))
    assert response.stop == "limit"
    assert response.tool_calls == []


def test_unparseable_tool_calls_count_as_invalid_output():
    # Not recorded: written from Ollama's documented behaviour.
    assert answer(500, {"error": "error parsing tool call: raw='{'"}).stop == "invalid"


@pytest.mark.parametrize(
    ("status", "error", "category", "hint", "retryable"),
    [
        (404, "model 'x' not found", FailureCategory.PROVIDER_REJECTED, "ollama pull", False),
        (
            400,
            "the prompt is longer than the context length currently available to the model",
            FailureCategory.PROVIDER_REJECTED,
            "OLLAMA_CONTEXT_TOKENS",
            False,
        ),
        (
            400,
            "x does not support tools",
            FailureCategory.PROVIDER_REJECTED,
            "choose a model",
            False,
        ),
        (500, "secret-echo", FailureCategory.PROVIDER_UNAVAILABLE, "HTTP 500", True),
    ],
)
def test_errors_are_classified_and_say_what_to_do(status, error, category, hint, retryable):
    with pytest.raises(ProviderError, match=hint) as caught:
        answer(status, {"error": error})
    assert caught.value.category == category
    assert caught.value.retryable is retryable
    assert "secret-echo" not in str(caught.value)


@pytest.mark.parametrize(
    ("raised", "category"),
    [
        (httpx.ReadTimeout("slow"), FailureCategory.PROVIDER_TIMEOUT),
        (httpx.ConnectError("refused"), FailureCategory.PROVIDER_UNAVAILABLE),
    ],
)
def test_network_errors(raised, category):
    def handler(_):
        raise raised

    with pytest.raises(ProviderError) as caught:
        provider(handler).complete(REQUEST)
    assert caught.value.category == category
    assert caught.value.retryable


@pytest.mark.parametrize("content", [{}, {"message": {}}, body(tool_calls=[{"function": {}}])])
def test_foreign_replies_are_errors(content):
    with pytest.raises(ProviderError, match="not a valid Ollama response"):
        answer(200, content)


def test_digest_identifies_the_weights():
    tags = {
        "models": [
            {"name": "other:latest", "digest": "a"},
            {"name": "some-model:latest", "digest": "b"},
        ]
    }
    assert provider(lambda _: httpx.Response(200, json=tags)).digest() == "b"
    assert provider(lambda _: httpx.Response(500)).digest() is None


def test_references_are_inlined_without_losing_constraints():
    schema = inline_references(PatchDraft.model_json_schema())
    assert "$" not in json.dumps(list(_keys(schema)))
    assert schema["properties"]["regression_test"]["properties"]["path"]["type"] == "string"


def _keys(value):
    if isinstance(value, dict):
        yield from value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _keys(item)
