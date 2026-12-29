from tracepilot.config import Settings
from tracepilot.errors import Conflict
from tracepilot.providers.anthropic import AnthropicProvider
from tracepilot.providers.base import ModelProvider
from tracepilot.providers.deterministic import DeterministicProvider
from tracepilot.providers.ollama import OllamaProvider


def anthropic_configured(settings: Settings) -> bool:
    return settings.anthropic_api_key is not None and settings.anthropic_model is not None


def build_provider(name: str, settings: Settings) -> ModelProvider:
    if name == "deterministic":
        return DeterministicProvider()
    if name == "anthropic" and settings.anthropic_api_key and settings.anthropic_model:
        return AnthropicProvider(
            api_key=settings.anthropic_api_key.get_secret_value(),
            model=settings.anthropic_model,
            base_url=settings.anthropic_base_url,
            effort=settings.anthropic_effort,
        )
    if name == "ollama" and settings.ollama_model:
        return OllamaProvider(
            model=settings.ollama_model,
            base_url=settings.ollama_url,
            context_tokens=settings.ollama_context_tokens,
        )
    raise Conflict(f"provider '{name}' is not configured", code="provider_not_configured")
