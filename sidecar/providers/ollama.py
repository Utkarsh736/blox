"""Ollama local provider (default)."""
from __future__ import annotations

import logging
import time
from typing import Any, Optional
import httpx
import orjson

from .base import LLMProvider, GenerateResult
from app.config import get_settings

logger = logging.getLogger("blox.providers")


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.base = self.settings.ollama_base_url.rstrip("/")
        self.default_model = self.settings.ollama_model

    async def _installed_models(self, client: httpx.AsyncClient) -> list[str]:
        r = await client.get(f"{self.base}/api/tags")
        r.raise_for_status()
        data = r.json()
        return [
            m["name"]
            for m in data.get("models", [])
            if isinstance(m, dict) and isinstance(m.get("name"), str)
        ]

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                return bool(await self._installed_models(client))
        except Exception:
            return False

    async def _resolve_model(self, client: httpx.AsyncClient, requested: str) -> str:
        installed = await self._installed_models(client)
        if not installed or requested in installed:
            return requested
        for name in installed:
            if name.split(":", 1)[0] == requested.split(":", 1)[0]:
                return name
        logger.warning(
            "Ollama model %s is not installed; falling back to %s",
            requested,
            installed[0],
        )
        return installed[0]

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        schema: Optional[dict] = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        model: Optional[str] = None,
    ) -> GenerateResult:
        start = time.perf_counter()

        async with httpx.AsyncClient(timeout=self.settings.ollama_timeout) as client:
            model = await self._resolve_model(client, model or self.default_model)

            payload: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens,
                },
            }
            if schema:
                # Ollama 0.5+ accepts a JSON schema as the format, which gives
                # constrained decoding and avoids asking the model to echo the
                # schema back in its answer.
                payload["format"] = schema
                payload["messages"] = [
                    {
                        "role": "system",
                        "content": "Return only a JSON object that matches the requested schema.",
                    }
                ] + list(messages)

            r = await client.post(f"{self.base}/api/chat", json=payload)
            if schema and r.status_code in (400, 422):
                # Older Ollama releases only understand format="json"; retry
                # with the schema described in the system prompt.
                schema_str = orjson.dumps(schema).decode()
                payload["format"] = "json"
                payload["messages"] = [
                    {
                        "role": "system",
                        "content": (
                            "You must respond with a valid JSON object that strictly "
                            f"conforms to this JSON Schema:\n{schema_str}\n"
                            "Do not include any text outside the JSON object."
                        ),
                    }
                ] + list(messages)
                r = await client.post(f"{self.base}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()

        latency = int((time.perf_counter() - start) * 1000)
        content = data.get("message", {}).get("content", "")
        eval_count = data.get("eval_count")
        prompt_eval = data.get("prompt_eval_count")

        if schema:
            try:
                parsed = orjson.loads(content)
            except Exception:
                # best-effort cleanup
                content = content.strip()
                if content.startswith("```"):
                    content = content.split("\n", 1)[-1]
                    if content.endswith("```"):
                        content = content.rsplit("```", 1)[0]
                parsed = orjson.loads(content)
            return GenerateResult(
                content=parsed,
                provider=self.name,
                model=model,
                tokens_in=prompt_eval,
                tokens_out=eval_count,
                latency_ms=latency,
                raw=data,
            )

        return GenerateResult(
            content=content,
            provider=self.name,
            model=model,
            tokens_in=prompt_eval,
            tokens_out=eval_count,
            latency_ms=latency,
            raw=data,
        )
