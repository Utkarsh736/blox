"""Google Gemini free-tier provider (via generative language API)."""
from __future__ import annotations

import time
from typing import Any, Optional
import httpx
import orjson

from .base import LLMProvider, GenerateResult
from app.config import get_settings


class GeminiProvider(LLMProvider):
    name = "gemini"
    DEFAULT_MODEL = "gemini-2.0-flash"
    FALLBACK_MODELS = ["gemini-1.5-flash", "gemini-2.0-flash-lite"]

    def __init__(self) -> None:
        self.settings = get_settings()
        self.api_key = self.settings.gemini_api_key
        self.base = "https://generativelanguage.googleapis.com/v1beta"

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
            raise RuntimeError("GEMINI_API_KEY not configured")

        model = model or self.DEFAULT_MODEL
        start = time.perf_counter()

        # Convert OpenAI-style messages to Gemini contents
        contents = []
        system_instruction = None
        for m in messages:
            role = m["role"]
            if role == "system":
                system_instruction = m["content"]
                continue
            gemini_role = "user" if role == "user" else "model"
            contents.append({"role": gemini_role, "parts": [{"text": m["content"]}]})

        if schema:
            schema_str = orjson.dumps(schema).decode()
            instr = (
                "Respond only with a valid JSON object that conforms to this schema:\n"
                f"{schema_str}"
            )
            system_instruction = (system_instruction or "") + "\n" + instr

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if schema:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        url = f"{self.base}/models/{model}:generateContent?key={self.api_key}"
        async with httpx.AsyncClient(timeout=self.settings.cloud_timeout) as client:
            r = await client.post(url, json=payload)
            if r.status_code == 429 or r.status_code >= 500:
                raise RuntimeError(f"Gemini rate/server error: {r.status_code}")
            r.raise_for_status()
            data = r.json()

        latency = int((time.perf_counter() - start) * 1000)
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            raise RuntimeError(f"Unexpected Gemini response: {data}") from e

        usage = data.get("usageMetadata", {})

        if schema:
            try:
                parsed = orjson.loads(text)
            except Exception:
                cleaned = text.strip()
                if cleaned.startswith("```"):
                    cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0]
                parsed = orjson.loads(cleaned)
            return GenerateResult(
                content=parsed,
                provider=self.name,
                model=model,
                tokens_in=usage.get("promptTokenCount"),
                tokens_out=usage.get("candidatesTokenCount"),
                latency_ms=latency,
                raw=data,
            )

        return GenerateResult(
            content=text,
            provider=self.name,
            model=model,
            tokens_in=usage.get("promptTokenCount"),
            tokens_out=usage.get("candidatesTokenCount"),
            latency_ms=latency,
            raw=data,
        )
