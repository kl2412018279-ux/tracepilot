"""Anthropic Messages API adapter."""

from typing import Any

import anthropic
from anthropic.types import ToolUseBlock

from tracepilot.enums import FailureCategory
from tracepilot.providers.base import (
    ModelRequest,
    ModelResponse,
    ProviderError,
    ToolCall,
    Usage,
)

# JSON Schema keywords that strict tool schemas don't support. The application validates every
# argument against the full pydantic model anyway, so dropping them here loses nothing.
_UNSUPPORTED = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "pattern",
    "default",
    "title",
}


def strict_schema(schema: Any, *, is_properties: bool = False) -> Any:
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {
        key: strict_schema(value, is_properties=key in {"properties", "$defs"})
        for key, value in schema.items()
        if is_properties or key not in _UNSUPPORTED
    }
    if not is_properties and result.get("type") == "object":
        result["additionalProperties"] = False
        result.setdefault("properties", {})
        result["required"] = list(result["properties"])
    return result


class AnthropicProvider:
    name = "anthropic"
    billed = True

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        effort: str | None = None,
        http_client: Any = None,
    ) -> None:
        self.model = model
        self._effort = effort
        # Retries are owned by ModelCaller, which records every attempt and enforces budgets.
        self._client = anthropic.Anthropic(
            api_key=api_key, base_url=base_url, max_retries=0, http_client=http_client
        )

    def complete(self, request: ModelRequest) -> ModelResponse:
        extra: dict[str, Any] = {}
        if self._effort:
            extra["output_config"] = {"effort": self._effort}
        try:
            message = self._client.messages.create(
                model=self.model,
                max_tokens=request.max_output_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.context}],
                tools=[
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "input_schema": strict_schema(tool.input_schema),
                        "strict": True,
                    }
                    for tool in request.tools
                ],
                # Forced tool use is rejected by several current models, so the instruction to
                # call a tool is in the prompt and a reply without one is handled as invalid.
                tool_choice={"type": "auto"},
                timeout=request.timeout_seconds,
                **extra,
            )
        except anthropic.APITimeoutError as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_TIMEOUT,
                f"no response within {request.timeout_seconds:g}s",
                retryable=True,
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_UNAVAILABLE, "connection failed", retryable=True
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(
                FailureCategory.PROVIDER_RATE_LIMITED,
                "rate limited",
                retryable=True,
                retry_after=_retry_after(exc),
            ) from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise ProviderError(
                    FailureCategory.PROVIDER_UNAVAILABLE,
                    f"provider returned HTTP {exc.status_code}",
                    retryable=True,
                    retry_after=_retry_after(exc),
                ) from exc
            # The body may echo request content, so only the status is kept.
            raise ProviderError(
                FailureCategory.PROVIDER_REJECTED,
                f"provider rejected the request with HTTP {exc.status_code}",
                retryable=False,
            ) from exc

        reported = message.usage
        usage = Usage(
            input_tokens=reported.input_tokens
            + (reported.cache_creation_input_tokens or 0)
            + (reported.cache_read_input_tokens or 0),
            output_tokens=reported.output_tokens,
        )
        if message.stop_reason == "refusal":
            raise ProviderError(
                FailureCategory.PROVIDER_REFUSED,
                "the model declined the request",
                retryable=False,
                usage=usage,
            )
        if message.stop_reason == "max_tokens":
            return ModelResponse([], usage, "limit")
        # Tool calls are only trustworthy when the model stopped in order to call tools.
        if message.stop_reason not in ("tool_use", "end_turn"):
            return ModelResponse([], usage, "invalid")
        calls = [
            ToolCall(block.name, dict(block.input))
            for block in message.content
            if isinstance(block, ToolUseBlock) and isinstance(block.input, dict)
        ]
        return ModelResponse(calls, usage)


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    try:
        return float(exc.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
