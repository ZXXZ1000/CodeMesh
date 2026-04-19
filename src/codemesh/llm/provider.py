from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class LlmProviderConfig:
    """Configuration shared by concrete LLM provider implementations."""

    model: str
    timeout: int = 300  # Increased to 300s for complex reasoning tasks with xhigh effort


class LlmProvider(Protocol):
    """Unified interface for synchronous and streaming LLM generation."""

    model: str

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        """Return a complete model response for a prompt."""

        ...

    def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        """Yield response chunks for a prompt as they become available."""

        ...
