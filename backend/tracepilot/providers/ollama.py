"""Ollama adapter: open models on the operator's own computer, without a key or a charge."""

import json
from typing import Any

import httpx

from tracepilot.enums import FailureCategory
from tracepilot.providers.base import (
    ModelRequest,
    ModelResponse,
    ProviderError,
    ToolCall,
    Usage,
)


def inline_references(schema: Any, definitions: dict[str, Any] | None = None) -> Any:
    """Replace `$ref` by its target: Ollama parses tool properties into types without it."""
    if isinstance(schema, list):
        return [inline_references(item, definitions) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if definitions is None:
        definitions = schema.get("$defs", {})
    if "$ref" in schema:
        target = definitions[schema["$ref"].rpartition("/")[2]]
        rest = {k: v for k, v in schema.items() if k != "$ref"}
        return inline_references({**target, **rest}, definitions)
    return {k: inline_references(v, definitions) for k, v in schema.items() if k != "$defs"}


class OllamaProvider:
    name = "ollama"
    billed = False

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        context_tokens: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self.context_tokens = context_tokens
        self._client = httpx.Client(base_url=base_url, transport=transport)

    def digest(self) -> str | None:
        """Identifies the exact weights, because a model name can point to new ones later."""
        try:
            response = self._client.get("/api/tags", timeout=10)
            response.raise_for_status()
            models = response.json()["models"]
        except (httpx.HTTPError, ValueError, KeyError):
            return None
        names = {self.model, f"{self.model}:latest"}
        return next((str(m["digest"]) for m in models if m["name"] in names), None)

    def complete(self, request: ModelRequest) -> ModelResponse:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.context},
            ],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": inline_references(tool.input_schema),
                    },
                }
                for tool in request.tools
            ],
            "stream": False,
            # Evidence must never be dropped silently, so a context that is too long is an error.
            "truncate": False,
            "shift": False,
            "options": {
                "num_ctx": self.context_tokens,
                "num_predict": request.max_output_tokens,
            },
        }
        try:
            response = self._client.post("/api/chat", json=body, timeout=request.timeout_seconds)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_TIMEOUT,
                f"no response within {request.timeout_seconds:g}s",
                retryable=True,
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_UNAVAILABLE,
                "connection failed; is Ollama running?",
                retryable=True,
            ) from exc
        if response.status_code != 200:
            return self._failure(response)
        return self._parse(response)

    def _failure(self, response: httpx.Response) -> ModelResponse:
        """Raise a classified error. Ollama's own text is only inspected, as it may echo input."""
        status, text = response.status_code, response.text.lower()
        if "parsing tool call" in text:
            return ModelResponse([], stop="invalid")
        if status == 404:
            problem = f"Ollama has no model '{self.model}'; install it with `ollama pull`"
        elif status == 400 and "context" in text:
            problem = (
                f"the evidence does not fit into {self.context_tokens} context tokens;"
                " raise TRACEPILOT_OLLAMA_CONTEXT_TOKENS"
            )
        elif status == 400 and "does not support tools" in text:
            problem = f"'{self.model}' does not support tools; choose a model that does"
        else:
            problem = f"Ollama returned HTTP {status}"
        temporary = status == 429 or status >= 500
        raise ProviderError(
            FailureCategory.PROVIDER_UNAVAILABLE
            if temporary
            else FailureCategory.PROVIDER_REJECTED,
            problem,
            retryable=temporary,
        )

    def _parse(self, response: httpx.Response) -> ModelResponse:
        try:
            data = response.json()
            usage = Usage(data.get("prompt_eval_count"), data.get("eval_count"))
            if data["done_reason"] == "length":
                return ModelResponse([], usage, "limit")
            if data["done_reason"] != "stop":
                return ModelResponse([], usage, "invalid")
            functions = [c["function"] for c in data["message"].get("tool_calls") or []]
            calls = [ToolCall(str(f["name"]), _arguments(f["arguments"])) for f in functions]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_UNAVAILABLE,
                "the server's reply is not a valid Ollama response",
                retryable=False,
            ) from exc
        return ModelResponse(calls, usage)


def _arguments(value: Any) -> dict[str, Any]:
    parsed = json.loads(value) if isinstance(value, str) else value
    if not isinstance(parsed, dict):
        raise TypeError("tool arguments are not an object")
    return parsed
