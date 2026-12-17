"""Groq free-tier provider (OpenAI-compatible)."""
from __future__ import annotations

import time
from typing import Any, Optional
import httpx
import orjson

from .base import LLMProvider, GenerateResult
from app.config import get_settings


class GroqProvider(LLMProvider):
    name = "groq"
    # Models currently listed on Groq's free plan.
    DEFAULT_MODEL = "openai/gpt-oss-120b"
    FALLBACK_MODELS = ["openai/gpt-oss-20b", "qwen/qwen3.8-27b"]

    def __init__(self) -> None:
        self.settings = get_settings()
        self.api_key = self.settings.groq_api_key
        self.base = "https://api.groq.com/openai/v1"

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
            raise RuntimeError("GROQ_API_KEY not configured")

        model = model or self.DEFAULT_MODEL
        start = time.perf_counter()

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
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
                raise RuntimeError(f"Groq rate/server error: {r.status_code}")
            r.raise_for_status()
            data = r.json()

        latency = int((time.perf_counter() - start) * 1000)
        choice = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})

        if schema:
            try:
                parsed = orjson.loads(choice)
            except Exception:
                parsed = orjson.loads(choice.strip().strip("`").removeprefix("json"))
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
