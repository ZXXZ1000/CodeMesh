from __future__ import annotations

import json
import logging
import os
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from codemesh.llm.codex_provider import CodexProvider
from codemesh.llm.provider import LlmProvider, LlmProviderConfig

logger = logging.getLogger(__name__)

ENV_CODEX_MODEL = "CODEMESH_CODEX_MODEL"
ENV_LLM_TIMEOUT_SECONDS = "CODEMESH_LLM_TIMEOUT_SECONDS"
ENV_CODEX_TIMEOUT_SECONDS = "CODEMESH_CODEX_TIMEOUT_SECONDS"
ENV_GEMINI_API_KEY = "GEMINI_API_KEY"
ENV_ANTHROPIC_API_KEY = "ANTHROPIC_API_KEY"
ENV_GEMINI_MODEL = "CODEMESH_GEMINI_MODEL"
ENV_ANTHROPIC_MODEL = "CODEMESH_ANTHROPIC_MODEL"
ENV_GEMINI_TIMEOUT_SECONDS = "CODEMESH_GEMINI_TIMEOUT_SECONDS"
ENV_ANTHROPIC_TIMEOUT_SECONDS = "CODEMESH_ANTHROPIC_TIMEOUT_SECONDS"
DEFAULT_CODEX_MODEL = "gpt-5.4"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-20250514"
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_MAX_TOKENS = 1024
DEFAULT_PROVIDER_ORDER = ("codex", "gemini", "anthropic")


@dataclass(frozen=True, slots=True)
class ProviderFailure:
    """Failure captured while walking the provider chain."""

    name: str
    detail: str


@dataclass(frozen=True, slots=True)
class _ProviderEntry:
    name: str
    provider: LlmProvider


class FallbackProviderError(RuntimeError):
    """Raised when every provider in the fallback chain fails."""

    def __init__(
        self,
        failures: Sequence[ProviderFailure],
        *,
        stream_started: bool = False,
    ) -> None:
        self.failures = tuple(failures)
        failure_summary = "; ".join(
            f"{failure.name}: {failure.detail}" for failure in self.failures
        )
        guidance = (
            "stream already started, so the response cannot safely switch providers"
            if stream_started
            else "caller must decide whether to fail closed or use an explicit non-LLM fallback"
        )
        super().__init__(f"all LLM providers failed ({failure_summary}); {guidance}")


class FallbackProvider:
    """Try a list of providers in order until one succeeds."""

    model: str

    def __init__(
        self,
        *providers: _ProviderEntry | LlmProvider | tuple[str, LlmProvider],
    ) -> None:
        entries = tuple(self._normalize_provider(provider) for provider in providers)
        if not entries:
            raise ValueError("FallbackProvider requires at least one provider")
        self._providers = entries
        self.model = entries[0].provider.model

    @property
    def provider_names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self._providers)

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        failures: list[ProviderFailure] = []
        for index, entry in enumerate(self._providers):
            try:
                return entry.provider.generate(prompt, system_prompt=system_prompt)
            except Exception as exc:
                failures.append(self._build_failure(entry.name, exc))
                self._log_fallback(
                    failed_name=entry.name,
                    next_name=self._next_provider_name(index),
                    exc=exc,
                )
        raise FallbackProviderError(failures)

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        failures: list[ProviderFailure] = []
        for index, entry in enumerate(self._providers):
            emitted_output = False
            try:
                async for chunk in entry.provider.generate_stream(
                    prompt,
                    system_prompt=system_prompt,
                ):
                    emitted_output = True
                    yield chunk
                return
            except Exception as exc:
                failures.append(self._build_failure(entry.name, exc))
                if emitted_output:
                    raise FallbackProviderError(failures, stream_started=True) from exc
                self._log_fallback(
                    failed_name=entry.name,
                    next_name=self._next_provider_name(index),
                    exc=exc,
                )
        raise FallbackProviderError(failures)

    def _normalize_provider(
        self,
        provider: _ProviderEntry | LlmProvider | tuple[str, LlmProvider],
    ) -> _ProviderEntry:
        if isinstance(provider, _ProviderEntry):
            return provider
        if isinstance(provider, tuple):
            name, resolved_provider = provider
            normalized_name = name.strip()
            if not normalized_name:
                raise ValueError("provider name must not be empty")
            return _ProviderEntry(name=normalized_name, provider=resolved_provider)
        return _ProviderEntry(
            name=self._default_provider_name(provider),
            provider=provider,
        )

    def _default_provider_name(self, provider: LlmProvider) -> str:
        class_name = provider.__class__.__name__
        base_name = class_name.removesuffix("Provider")
        return base_name.lower() or class_name.lower()

    def _build_failure(self, name: str, exc: Exception) -> ProviderFailure:
        detail = str(exc).strip() or exc.__class__.__name__
        return ProviderFailure(name=name, detail=detail)

    def _next_provider_name(self, index: int) -> str | None:
        next_index = index + 1
        if next_index >= len(self._providers):
            return None
        return self._providers[next_index].name

    def _log_fallback(
        self,
        *,
        failed_name: str,
        next_name: str | None,
        exc: Exception,
    ) -> None:
        if next_name is None:
            logger.warning(
                "llm provider %s failed and no fallback remains: %s",
                failed_name,
                exc,
            )
            return
        logger.warning(
            "llm provider %s failed, falling back to %s: %s",
            failed_name,
            next_name,
            exc,
        )


class _GeminiApiProvider:
    """Minimal Gemini REST provider used only by the fallback chain."""

    model: str

    def __init__(self, config: LlmProviderConfig, *, api_key: str) -> None:
        self._config = config
        self.model = config.model
        self._api_key = api_key

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ]
        }
        if system_prompt:
            payload["systemInstruction"] = {
                "role": "user",
                "parts": [{"text": system_prompt}],
            }
        response_payload = self._post_json(
            url=(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.model}:generateContent?key={self._api_key}"
            ),
            payload=payload,
            provider_name="gemini",
        )
        text = _extract_gemini_text(response_payload)
        if not text:
            raise RuntimeError("gemini returned an empty text response")
        return text

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        yield self.generate(prompt, system_prompt=system_prompt)

    def _post_json(
        self,
        *,
        url: str,
        payload: Mapping[str, Any],
        provider_name: str,
    ) -> dict[str, Any]:
        request = Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return _load_json_response(
            request,
            timeout=self._config.timeout,
            provider_name=provider_name,
        )


class _AnthropicApiProvider:
    """Minimal Anthropic REST provider used only by the fallback chain."""

    model: str

    def __init__(self, config: LlmProviderConfig, *, api_key: str) -> None:
        self._config = config
        self.model = config.model
        self._api_key = api_key

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": ANTHROPIC_MAX_TOKENS,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            payload["system"] = system_prompt
        request = Request(
            url="https://api.anthropic.com/v1/messages",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "content-type": "application/json",
                "x-api-key": self._api_key,
                "anthropic-version": ANTHROPIC_VERSION,
            },
            method="POST",
        )
        response_payload = _load_json_response(
            request,
            timeout=self._config.timeout,
            provider_name="anthropic",
        )
        text = _extract_anthropic_text(response_payload)
        if not text:
            raise RuntimeError("anthropic returned an empty text response")
        return text

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        yield self.generate(prompt, system_prompt=system_prompt)


def build_default_provider_chain(
    *,
    environ: Mapping[str, str] | None = None,
    order: Sequence[str] = DEFAULT_PROVIDER_ORDER,
    codex_config: LlmProviderConfig | None = None,
    gemini_config: LlmProviderConfig | None = None,
    anthropic_config: LlmProviderConfig | None = None,
) -> FallbackProvider:
    """Build the default Codex -> Gemini -> Anthropic fallback chain."""

    active_environ = environ if environ is not None else os.environ
    unknown = sorted(set(order) - set(DEFAULT_PROVIDER_ORDER))
    if unknown:
        raise ValueError(f"unknown provider names in order: {', '.join(unknown)}")

    codex_model = active_environ.get(ENV_CODEX_MODEL, DEFAULT_CODEX_MODEL).strip()
    gemini_model = active_environ.get(ENV_GEMINI_MODEL, DEFAULT_GEMINI_MODEL).strip()
    anthropic_model = active_environ.get(ENV_ANTHROPIC_MODEL, DEFAULT_ANTHROPIC_MODEL).strip()
    resolved_codex_config = codex_config or LlmProviderConfig(
        model=codex_model,
        timeout=_resolve_timeout(
            active_environ,
            specific_key=ENV_CODEX_TIMEOUT_SECONDS,
        ),
    )
    resolved_gemini_config = gemini_config or LlmProviderConfig(
        model=gemini_model,
        timeout=_resolve_timeout(
            active_environ,
            specific_key=ENV_GEMINI_TIMEOUT_SECONDS,
        ),
    )
    resolved_anthropic_config = anthropic_config or LlmProviderConfig(
        model=anthropic_model,
        timeout=_resolve_timeout(
            active_environ,
            specific_key=ENV_ANTHROPIC_TIMEOUT_SECONDS,
        ),
    )

    available: dict[str, _ProviderEntry] = {
        "codex": _ProviderEntry(
            name="codex",
            provider=CodexProvider(resolved_codex_config),
        )
    }

    gemini_api_key = active_environ.get(ENV_GEMINI_API_KEY, "").strip()
    if gemini_api_key:
        available["gemini"] = _ProviderEntry(
            name="gemini",
            provider=_GeminiApiProvider(resolved_gemini_config, api_key=gemini_api_key),
        )
    else:
        logger.info("skipping gemini fallback because GEMINI_API_KEY is not configured")

    anthropic_api_key = active_environ.get(ENV_ANTHROPIC_API_KEY, "").strip()
    if anthropic_api_key:
        available["anthropic"] = _ProviderEntry(
            name="anthropic",
            provider=_AnthropicApiProvider(
                resolved_anthropic_config,
                api_key=anthropic_api_key,
            ),
        )
    else:
        logger.info("skipping anthropic fallback because ANTHROPIC_API_KEY is not configured")

    providers = [available[name] for name in order if name in available]
    if not providers:
        raise ValueError("default provider chain resolved to zero configured providers")

    return FallbackProvider(*(entry for entry in providers))


def _resolve_timeout(
    environ: Mapping[str, str],
    *,
    specific_key: str,
) -> int:
    for key in (specific_key, ENV_LLM_TIMEOUT_SECONDS):
        raw_value = environ.get(key, "").strip()
        if not raw_value:
            continue
        try:
            parsed = int(raw_value)
        except ValueError:
            logger.warning("ignoring non-integer LLM timeout override %s=%r", key, raw_value)
            continue
        if parsed <= 0:
            logger.warning("ignoring non-positive LLM timeout override %s=%r", key, raw_value)
            continue
        return parsed
    return LlmProviderConfig(model=DEFAULT_CODEX_MODEL).timeout


def _load_json_response(
    request: Request,
    *,
    timeout: int,
    provider_name: str,
) -> dict[str, Any]:
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = _read_http_error(exc)
        raise RuntimeError(f"{provider_name} request failed: {detail}") from exc
    except URLError as exc:
        reason = exc.reason if isinstance(exc.reason, str) else repr(exc.reason)
        raise RuntimeError(f"{provider_name} request failed: {reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{provider_name} returned invalid JSON") from exc

    if not isinstance(payload, dict):
        raise RuntimeError(f"{provider_name} returned an unexpected JSON payload")
    return payload


def _read_http_error(exc: HTTPError) -> str:
    try:
        raw_body = exc.read().decode("utf-8")
    except OSError:
        raw_body = ""
    if not raw_body.strip():
        return f"http {exc.code}"
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return " ".join(raw_body.split())
    if isinstance(payload, dict):
        if isinstance(payload.get("error"), dict):
            message = payload["error"].get("message")
            if isinstance(message, str) and message.strip():
                return message.strip()
        message = payload.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    return " ".join(raw_body.split())


def _extract_gemini_text(payload: Mapping[str, Any]) -> str:
    parts: list[str] = []
    candidates = payload.get("candidates")
    if isinstance(candidates, list):
        for candidate in candidates:
            if not isinstance(candidate, Mapping):
                continue
            content = candidate.get("content")
            if not isinstance(content, Mapping):
                continue
            content_parts = content.get("parts")
            if not isinstance(content_parts, list):
                continue
            for part in content_parts:
                if not isinstance(part, Mapping):
                    continue
                text = part.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
    if parts:
        return "".join(parts)

    prompt_feedback = payload.get("promptFeedback")
    if isinstance(prompt_feedback, Mapping):
        block_reason = prompt_feedback.get("blockReason")
        if isinstance(block_reason, str) and block_reason:
            raise RuntimeError(f"gemini blocked the prompt: {block_reason}")
    raise RuntimeError("gemini returned no text candidates")


def _extract_anthropic_text(payload: Mapping[str, Any]) -> str:
    parts: list[str] = []
    content = payload.get("content")
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, Mapping):
                continue
            text = item.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
    if parts:
        return "".join(parts)
    raise RuntimeError("anthropic returned no text content")
