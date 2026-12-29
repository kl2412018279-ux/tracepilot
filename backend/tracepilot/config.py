"""Server-side configuration. Credentials live here and are never returned by the API."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # An empty variable means "not set"; otherwise an empty API key would count as configured.
    model_config = SettingsConfigDict(
        env_prefix="TRACEPILOT_", env_ignore_empty=True, extra="ignore"
    )

    database_url: str = "postgresql+psycopg://tracepilot:tracepilot@localhost:5432/tracepilot"
    log_level: str = "INFO"

    # Demo mode seeds synthetic users with well-known tokens. Never enable on a shared network.
    demo_mode: bool = False
    demo_responder_token: SecretStr = SecretStr("demo-responder-token")
    demo_reviewer_token: SecretStr = SecretStr("demo-reviewer-token")
    demo_viewer_token: SecretStr = SecretStr("demo-viewer-token")

    freightflow_url: str = "http://127.0.0.1:8100"
    gateway_url: str = "http://127.0.0.1:8200"
    freightflow_repo: Path = REPO_ROOT / "demo" / "freightflow"

    # --- Model provider ---
    provider: Literal["deterministic", "anthropic", "ollama"] = "deterministic"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_effort: Literal["low", "medium", "high"] | None = None
    # Any model that Ollama lists with the "tools" capability.
    ollama_model: str | None = None
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_context_tokens: int = Field(default=16_384, ge=2_048)
    # Cost is only reported when both prices are configured (USD per million tokens).
    price_input_per_mtok: float | None = Field(default=None, ge=0)
    price_output_per_mtok: float | None = Field(default=None, ge=0)
    provider_timeout_seconds: float = Field(default=120, gt=0)
    provider_max_attempts: int = Field(default=3, ge=1, le=6)
    provider_backoff_seconds: float = Field(default=1.0, ge=0)

    # --- Investigation limits ---
    max_model_calls: int = Field(default=16, ge=1)
    max_tool_calls: int = Field(default=20, ge=1)
    max_total_tokens: int = Field(default=300_000, ge=1)
    max_output_tokens: int = Field(default=16_000, ge=256)
    max_cost_usd: float | None = Field(default=None, gt=0)
    max_invalid_outputs: int = Field(default=2, ge=0)
    max_failed_tool_turns: int = Field(default=3, ge=1)
    investigation_deadline_seconds: int = Field(default=600, ge=1)
    max_evidence_chars: int = Field(default=12_000, ge=500)
    max_active_investigations_per_project: int = Field(default=5, ge=1)

    # --- Jobs ---
    job_lease_seconds: float = Field(default=30, gt=0)
    job_max_attempts: int = Field(default=3, ge=1)
    job_poll_seconds: float = Field(default=0.5, gt=0)

    # --- Patch validation: "review_only" never executes generated code. ---
    validation_mode: Literal["review_only", "docker"] = "review_only"
    sandbox_image: str = "tracepilot-sandbox:latest"
    sandbox_timeout_seconds: int = Field(default=60, ge=1)

    @model_validator(mode="after")
    def cost_limit_is_enforceable(self) -> Self:
        if self.max_cost_usd is not None and self.pricing() is None:
            raise ValueError("max_cost_usd needs both price settings, or it could never trigger")
        return self

    def pricing(self) -> tuple[float, float] | None:
        if self.price_input_per_mtok is None or self.price_output_per_mtok is None:
            return None
        return self.price_input_per_mtok, self.price_output_per_mtok


@lru_cache
def get_settings() -> Settings:
    return Settings()
