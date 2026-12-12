"""Common LLM provider interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional
import json


@dataclass
class GenerateResult:
    content: str | dict
    provider: str
    model: str
    tokens_in: Optional[int] = None
    tokens_out: Optional[int] = None
    latency_ms: Optional[int] = None
    raw: Any = None


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        schema: Optional[dict] = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        model: Optional[str] = None,
    ) -> GenerateResult:
        """Generate text or structured output. If schema is given, return a dict."""
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Optional embedding support. Raise NotImplementedError if unsupported."""
        raise NotImplementedError(f"{self.name} does not support embeddings")

    async def is_available(self) -> bool:
        return True
