"""Provider-neutral contract. Nothing outside this package knows which vendor is in use."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from tracepilot.enums import FailureCategory


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ModelRequest:
    """One self-contained request. `context` is the JSON text that carries all untrusted data."""

    system: str
    context: str
    tools: list[ToolDefinition]
    max_output_tokens: int
    timeout_seconds: float


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Usage:
    """None means the provider did not report a number; it is never replaced by zero."""

    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ModelResponse:
    tool_calls: list[ToolCall]
    usage: Usage = field(default_factory=Usage)
    # "limit": output was cut off. "invalid": the provider could not enforce the schema.
    stop: Literal["complete", "limit", "invalid"] = "complete"


class ProviderError(Exception):
    def __init__(
        self,
        category: FailureCategory,
        message: str,
        *,
        retryable: bool,
        retry_after: float | None = None,
        usage: Usage | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.retryable = retryable
        self.retry_after = retry_after
        self.usage = usage or Usage()


class ModelProvider(Protocol):
    name: str
    model: str
    # Whether calls cost money. Configured prices apply only then.
    billed: bool

    def complete(self, request: ModelRequest) -> ModelResponse: ...
