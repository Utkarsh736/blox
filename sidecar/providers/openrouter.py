"""OpenRouter free-tier provider."""
from __future__ import annotations

import time
from typing import Any, Optional
import httpx
import orjson

from .base import LLMProvider, GenerateResult
from app.config import get_settings


class OpenRouterProvider(LLMProvider):
    name = "openrouter"
    # Free models (as of late 2025 / 2026 — names may shift)
    DEFAULT_MODEL = "meta-llama/llama-3.2-3b-instruct:free"
    FALLBACK_MODELS = [
        "google/gemma-2-9b-it:free",
        "microsoft/phi-3-mini-128k-instruct:free",
        "qwen/qwen-2-7b-instruct:free",
    ]

    def __init__(self) -> None:
        self.settings = get_settings()
        self.api_key = self.settings.openrouter_api_key
        self.base = "https://openrouter.ai/api/v1"

    async def is_available(self) -> bool:
        return bool(self.api_key)

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        schema: Optional[dict] = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        model: Optional[str] = None,
    ) -> GenerateResult:
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY not configured")

        model = model or self.DEFAULT_MODEL
        start = time.perf_counter()

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://localhost/blox",
            "X-Title": "Blox Local Interview Prep",
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if schema:
            payload["response_format"] = {"type": "json_object"}
            schema_str = orjson.dumps(schema).decode()
            system = (
                "Respond only with a valid JSON object that conforms to this schema:\n"
                f"{schema_str}"
            )
            messages = [{"role": "system", "content": system}] + list(messages)
            payload["messages"] = messages

        async with httpx.AsyncClient(timeout=self.settings.cloud_timeout) as client:
            r = await client.post(
                f"{self.base}/chat/completions",
                headers=headers,
                json=payload,
            )
            if r.status_code == 429 or r.status_code >= 500:
                raise RuntimeError(f"OpenRouter rate/server error: {r.status_code}")
            r.raise_for_status()
            data = r.json()

        latency = int((time.perf_counter() - start) * 1000)
        choice = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})

        if schema:
            try:
                parsed = orjson.loads(choice)
            except Exception:
                cleaned = choice.strip()
                if cleaned.startswith("```"):
                    cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
                parsed = orjson.loads(cleaned)
            return GenerateResult(
                content=parsed,
                provider=self.name,
                model=model,
                tokens_in=usage.get("prompt_tokens"),
                tokens_out=usage.get("completion_tokens"),
                latency_ms=latency,
                raw=data,
            )

        return GenerateResult(
            content=choice,
            provider=self.name,
            model=model,
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
            latency_ms=latency,
            raw=data,
        )
