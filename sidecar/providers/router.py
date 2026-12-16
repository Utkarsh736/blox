"""Provider router with ordered fallback and usage recording."""
from __future__ import annotations

import logging
from contextvars import ContextVar, Token
from typing import Optional

from .base import LLMProvider, GenerateResult
from .ollama import OllamaProvider
from .groq import GroqProvider
from .openrouter import OpenRouterProvider
from .gemini import GeminiProvider
from app.config import get_settings

logger = logging.getLogger("blox.providers")

# Per-request usage buffer. The DB dependency drains this before committing so
# provider calls get persisted in the same transaction as the endpoint's writes.
_usage_scope: ContextVar[Optional[list[dict]]] = ContextVar(
    "blox_usage_scope", default=None
)
_provider_selection: ContextVar[tuple[Optional[str], Optional[str]]] = ContextVar(
    "blox_provider_selection", default=(None, None)
)


def set_provider_selection(provider: Optional[str], model: Optional[str]) -> Token:
    return _provider_selection.set((provider, model))


def reset_provider_selection(token: Token) -> None:
    _provider_selection.reset(token)


def begin_usage_scope() -> Token:
    return _usage_scope.set([])


def reset_usage_scope(token: Token) -> None:
    _usage_scope.reset(token)


def drain_usage() -> list[dict]:
    scope = _usage_scope.get()
    if not scope:
        return []
    records = list(scope)
    scope.clear()
    return records


class ProviderRouter:
    """Tries providers in order: Ollama → Groq → OpenRouter → Gemini."""

    def __init__(self) -> None:
        self.providers: list[LLMProvider] = [
            OllamaProvider(),
            GroqProvider(),
            OpenRouterProvider(),
            GeminiProvider(),
        ]

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        schema: Optional[dict] = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        preferred: Optional[str] = None,
        model: Optional[str] = None,
    ) -> GenerateResult:
        errors: list[str] = []
        selected_provider, selected_model = _provider_selection.get()
        preferred = preferred or selected_provider
        model = model or selected_model
        order = self.providers
        if preferred:
            preferred_list = [p for p in self.providers if p.name == preferred]
            others = [p for p in self.providers if p.name != preferred]
            order = preferred_list + others

        for provider in order:
            try:
                available = await provider.is_available()
                if not available:
                    continue
                result = await provider.generate(
                    messages,
                    schema=schema,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    model=model if not preferred or provider.name == preferred else None,
                )
                scope = _usage_scope.get()
                if scope is not None:
                    scope.append(
                        {
                            "provider": result.provider,
                            "model": result.model,
                            "request_type": "generate",
                            "tokens_in": result.tokens_in,
                            "tokens_out": result.tokens_out,
                        }
                    )
                return result
            except Exception as e:
                msg = f"{provider.name}: {type(e).__name__}: {e}"
                logger.warning("Provider failed — %s", msg)
                errors.append(msg)
                continue

        raise RuntimeError(
            "All LLM providers failed. Configure at least one of: "
            "Ollama (local), GROQ_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY.\n"
            + "\n".join(errors)
        )


_router: Optional[ProviderRouter] = None


def get_provider() -> ProviderRouter:
    global _router
    if _router is None:
        _router = ProviderRouter()
    return _router
