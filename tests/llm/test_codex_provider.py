from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from codemesh.llm import CodexProvider, CodexProviderError, LlmProviderConfig


class FakeStreamWriter:
    def __init__(self) -> None:
        self.buffer = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.buffer.extend(data)

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True


class FakeStreamReader:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    async def read(self, n: int = -1) -> bytes:
        if n < 0:
            data = b"".join(self._chunks)
            self._chunks.clear()
            return data
        if not self._chunks:
            return b""
        chunk = self._chunks.pop(0)
        if len(chunk) <= n:
            return chunk
        self._chunks.insert(0, chunk[n:])
        return chunk[:n]


class FakeAsyncProcess:
    def __init__(
        self,
        *,
        stdout_chunks: list[bytes],
        stderr_chunks: list[bytes] | None = None,
        returncode: int = 0,
    ) -> None:
        self.stdin = FakeStreamWriter()
        self.stdout = FakeStreamReader(stdout_chunks)
        self.stderr = FakeStreamReader(stderr_chunks or [])
        self.returncode: int | None = returncode

    async def wait(self) -> int:
        assert self.returncode is not None
        return self.returncode

    def kill(self) -> None:
        self.returncode = -9


def test_generate_invokes_codex_exec_and_returns_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        command = args[0]
        message_path = Path(command[command.index("--output-last-message") + 1])
        message_path.write_text('{"summary":"ok"}', encoding="utf-8")
        calls.append(
            {
                "command": command,
                "input": kwargs["input"],
                "env": kwargs["env"],
            }
        )
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test", timeout=30))

    response = provider.generate("Return JSON", system_prompt="You are strict.")

    assert json.loads(response) == {"summary": "ok"}
    assert calls
    assert calls[0]["command"][:4] == ["codex", "exec", "--model", "gpt-test"]
    assert "--skip-git-repo-check" in calls[0]["command"]
    assert "--ephemeral" in calls[0]["command"]
    assert "CODEX_HOME" in calls[0]["env"]
    assert "System instructions:" in calls[0]["input"]
    assert "You are strict." in calls[0]["input"]
    assert "User request:" in calls[0]["input"]


def test_generate_falls_back_to_stdout_and_extracts_last_json_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args[0],
            0,
            stdout='thinking...\n{"summary":"from-stdout","items":["a"]}\n',
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test"))

    response = provider.generate("Return JSON")

    assert json.loads(response) == {"summary": "from-stdout", "items": ["a"]}


def test_generate_raises_on_nonzero_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args[0], 7, stdout="", stderr="boom")

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test"))

    with pytest.raises(CodexProviderError, match="boom"):
        provider.generate("Return JSON")


def test_generate_raises_on_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=30)

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test", timeout=30))

    with pytest.raises(CodexProviderError, match="timed out"):
        provider.generate("Return JSON")


def test_generate_raises_on_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args[0], 0, stdout="not-json", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test"))

    with pytest.raises(CodexProviderError, match="valid JSON"):
        provider.generate("Return JSON")


def test_generate_stream_yields_chunked_json(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"summary": "x" * 400}
    process = FakeAsyncProcess(
        stdout_chunks=[
            json.dumps(payload)[:200].encode("utf-8"),
            json.dumps(payload)[200:].encode("utf-8"),
        ]
    )

    async def fake_create_subprocess_exec(*args: Any, **kwargs: Any) -> FakeAsyncProcess:
        assert "--ephemeral" in args
        assert "CODEX_HOME" in kwargs["env"]
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test"))

    async def collect_chunks() -> list[str]:
        chunks: list[str] = []
        async for chunk in provider.generate_stream("Return JSON"):
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(collect_chunks())

    assert len(chunks) >= 2
    assert json.loads("".join(chunks)) == payload
    assert bytes(process.stdin.buffer) == b"Return JSON"


def test_generate_stream_falls_back_to_output_file_when_stdout_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = {"summary": "from-file", "items": ["a", "b"]}

    async def fake_create_subprocess_exec(*args: Any, **kwargs: Any) -> FakeAsyncProcess:
        command = list(args)
        message_path = Path(command[command.index("--output-last-message") + 1])
        message_path.write_text(json.dumps(payload), encoding="utf-8")
        assert "--ephemeral" in command
        assert "CODEX_HOME" in kwargs["env"]
        return FakeAsyncProcess(stdout_chunks=[])

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    provider = CodexProvider(LlmProviderConfig(model="gpt-test"))

    async def collect_chunks() -> list[str]:
        chunks: list[str] = []
        async for chunk in provider.generate_stream("Return JSON"):
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(collect_chunks())

    assert json.loads("".join(chunks)) == payload
