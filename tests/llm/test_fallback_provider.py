from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from codemesh.llm import (
    FallbackProvider,
    FallbackProviderError,
    build_default_provider_chain,
)
from codemesh.llm import fallback_provider as fallback_module


class FakeProvider:
    def __init__(
        self,
        *,
        model: str,
        response: str | Exception = "ok",
    ) -> None:
        self.model = model
        self._response = response
        self.calls: list[tuple[str, str | None]] = []

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        self.calls.append((prompt, system_prompt))
        if isinstance(self._response, Exception):
            raise self._response
        return self._response

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        yield self.generate(prompt, system_prompt)


class StreamFailBeforeYieldProvider:
    def __init__(self, *, model: str, error: Exception) -> None:
        self.model = model
        self._error = error

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        raise self._error

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        raise self._error
        yield ""


class StreamFailAfterYieldProvider:
    def __init__(self, *, model: str, error: Exception) -> None:
        self.model = model
        self._error = error

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        raise self._error

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        yield "partial"
        raise self._error


def test_generate_falls_back_to_next_provider_and_logs_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    primary = FakeProvider(model="codex", response=RuntimeError("codex unavailable"))
    secondary = FakeProvider(model="gemini", response='{"summary":"ok"}')
    provider = FallbackProvider(("codex", primary), ("gemini", secondary))

    with caplog.at_level("WARNING"):
        response = provider.generate("Return JSON", system_prompt="Be strict.")

    assert response == '{"summary":"ok"}'
    assert primary.calls == [("Return JSON", "Be strict.")]
    assert secondary.calls == [("Return JSON", "Be strict.")]
    assert "falling back to gemini" in caplog.text


def test_generate_raises_clear_error_when_every_provider_fails() -> None:
    provider = FallbackProvider(
        ("codex", FakeProvider(model="codex", response=RuntimeError("cli boom"))),
        ("gemini", FakeProvider(model="gemini", response=RuntimeError("api boom"))),
    )

    with pytest.raises(FallbackProviderError, match="fail closed") as exc_info:
        provider.generate("Return JSON")

    assert "codex: cli boom" in str(exc_info.value)
    assert "gemini: api boom" in str(exc_info.value)


def test_generate_stream_falls_back_before_first_chunk() -> None:
    provider = FallbackProvider(
        (
            "codex",
            StreamFailBeforeYieldProvider(
                model="codex",
                error=RuntimeError("codex stream unavailable"),
            ),
        ),
        ("gemini", FakeProvider(model="gemini", response='{"summary":"ok"}')),
    )

    async def collect_chunks() -> list[str]:
        chunks: list[str] = []
        async for chunk in provider.generate_stream("Return JSON"):
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(collect_chunks())

    assert chunks == ['{"summary":"ok"}']


def test_generate_stream_raises_if_provider_breaks_after_output_started() -> None:
    provider = FallbackProvider(
        (
            "codex",
            StreamFailAfterYieldProvider(
                model="codex",
                error=RuntimeError("stream interrupted"),
            ),
        ),
        ("gemini", FakeProvider(model="gemini", response='{"summary":"unused"}')),
    )

    async def consume_stream() -> list[str]:
        chunks: list[str] = []
        async for chunk in provider.generate_stream("Return JSON"):
            chunks.append(chunk)
        return chunks

    with pytest.raises(FallbackProviderError, match="stream already started"):
        asyncio.run(consume_stream())


def test_build_default_provider_chain_uses_configured_order_and_available_keys() -> None:
    chain = build_default_provider_chain(
        environ={
            fallback_module.ENV_CODEX_MODEL: "gpt-custom",
            fallback_module.ENV_GEMINI_API_KEY: "gemini-key",
            fallback_module.ENV_ANTHROPIC_API_KEY: "anthropic-key",
        },
        order=("gemini", "codex", "anthropic"),
    )

    assert chain.provider_names == ("gemini", "codex", "anthropic")
    assert chain.model == fallback_module.DEFAULT_GEMINI_MODEL


def test_build_default_provider_chain_skips_missing_api_keys(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("INFO"):
        chain = build_default_provider_chain(environ={})

    assert chain.provider_names == ("codex",)
    assert "skipping gemini fallback" in caplog.text
    assert "skipping anthropic fallback" in caplog.text


def test_build_default_provider_chain_respects_timeout_overrides() -> None:
    chain = build_default_provider_chain(
        environ={
            fallback_module.ENV_LLM_TIMEOUT_SECONDS: "600",
            fallback_module.ENV_CODEX_TIMEOUT_SECONDS: "900",
        }
    )

    codex_entry = chain._providers[0]
    assert codex_entry.name == "codex"
    assert codex_entry.provider._config.timeout == 900


def test_build_default_provider_chain_ignores_invalid_timeout_override(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        chain = build_default_provider_chain(
            environ={fallback_module.ENV_CODEX_TIMEOUT_SECONDS: "not-a-number"}
        )

    codex_entry = chain._providers[0]
    assert codex_entry.provider._config.timeout == 300
    assert "ignoring non-integer LLM timeout override" in caplog.text
