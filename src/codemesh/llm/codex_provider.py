from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from json import JSONDecodeError, JSONDecoder
from pathlib import Path
from tempfile import NamedTemporaryFile

from codemesh.llm.provider import LlmProviderConfig
from codemesh.shared.infra import codex_runtime_environment

DEFAULT_CODEX_BIN = "codex"
ENV_CODEX_BIN = "CODEMESH_CODEX_BIN"
STREAM_CHUNK_SIZE = 256


class CodexProviderError(RuntimeError):
    """Raised when the Codex CLI call cannot produce a valid JSON response."""


class CodexProvider:
    """LLM provider backed by `codex exec`."""

    model: str

    def __init__(
        self,
        config: LlmProviderConfig,
        *,
        codex_bin: str | None = None,
        cwd: str | Path | None = None,
    ) -> None:
        self._config = config
        self.model = config.model
        self._codex_bin = codex_bin or os.environ.get(ENV_CODEX_BIN, DEFAULT_CODEX_BIN)
        self._cwd = Path(cwd).expanduser().resolve() if cwd is not None else None

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        response_text = self._run_codex(prompt, system_prompt=system_prompt)
        payload = self._extract_json_payload(response_text)
        return json.dumps(payload, ensure_ascii=False)

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        command = self._build_command()
        composed_prompt = self._compose_prompt(prompt, system_prompt=system_prompt)
        with NamedTemporaryFile(delete=False, suffix=".json") as temp_file:
            response_path = Path(temp_file.name)
        command.extend(["--output-last-message", str(response_path), "-"])

        try:
            runtime_context = codex_runtime_environment()
            runtime = runtime_context.__enter__()
            try:
                process = await asyncio.create_subprocess_exec(
                    *command,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd="/tmp",  # Use /tmp to avoid UTF-8 encoding issues with Chinese paths
                    env=runtime.env,
                )
            except BaseException:
                runtime_context.__exit__(*sys.exc_info())
                raise
        except OSError as exc:
            self._cleanup_response_path(response_path)
            raise CodexProviderError(f"failed to start codex exec: {exc}") from exc

        stdin = process.stdin
        stdout = process.stdout
        stderr = process.stderr
        if stdin is None or stdout is None or stderr is None:
            self._terminate_process(process)
            self._cleanup_response_path(response_path)
            raise CodexProviderError("codex exec did not expose the expected stdio pipes")

        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._config.timeout
        streamed_output: list[str] = []
        saw_output = False
        stderr_task = asyncio.create_task(stderr.read())

        try:
            stdin.write(composed_prompt.encode("utf-8"))
            await asyncio.wait_for(stdin.drain(), timeout=self._remaining_timeout(deadline))
            stdin.close()

            while True:
                chunk = await asyncio.wait_for(
                    stdout.read(STREAM_CHUNK_SIZE),
                    timeout=self._remaining_timeout(deadline),
                )
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                streamed_output.append(text)
                if text:
                    saw_output = True
                    yield text

            return_code = await asyncio.wait_for(
                process.wait(),
                timeout=self._remaining_timeout(deadline),
            )
            stderr_output = (await stderr_task).decode("utf-8", errors="replace")
            file_output = self._read_response_path(response_path)

            if return_code != 0:
                detail = self._compact_text(stderr_output)
                if not detail and not saw_output:
                    detail = self._compact_text("".join(streamed_output))
                if not detail:
                    detail = f"codex exec failed with exit code {return_code}"
                raise CodexProviderError(detail)

            if not saw_output:
                response_text = file_output or "".join(streamed_output)
                if not response_text.strip():
                    response_text = stderr_output
                if not response_text.strip():
                    raise CodexProviderError("codex exec returned an empty response")
                for index in range(0, len(response_text), STREAM_CHUNK_SIZE):
                    yield response_text[index:index + STREAM_CHUNK_SIZE]
        except TimeoutError as exc:
            self._terminate_process(process)
            raise CodexProviderError(
                f"codex exec timed out after {self._config.timeout}s"
            ) from exc
        finally:
            if not stderr_task.done():
                stderr_task.cancel()
            runtime_context.__exit__(None, None, None)
            self._cleanup_response_path(response_path)

    def _run_codex(self, prompt: str, *, system_prompt: str | None) -> str:
        command = self._build_command()
        composed_prompt = self._compose_prompt(prompt, system_prompt=system_prompt)
        with NamedTemporaryFile(delete=False, suffix=".json") as temp_file:
            response_path = Path(temp_file.name)
        command.extend(["--output-last-message", str(response_path), "-"])
        original_cwd = Path.cwd()

        try:
            with codex_runtime_environment() as runtime:
                os.chdir("/tmp")
                try:
                    completed = subprocess.run(
                        command,
                        input=composed_prompt,
                        text=True,
                        capture_output=True,
                        cwd="/tmp",
                        env=runtime.env,
                        check=False,
                        timeout=self._config.timeout,
                    )
                finally:
                    os.chdir(original_cwd)
        except subprocess.TimeoutExpired as exc:
            raise CodexProviderError(
                f"codex exec timed out after {self._config.timeout}s"
            ) from exc
        except OSError as exc:
            raise CodexProviderError(f"failed to start codex exec: {exc}") from exc

        try:
            file_output = response_path.read_text(encoding="utf-8")
        except OSError:
            file_output = ""
        try:
            response_path.unlink()
        except OSError:
            pass

        if completed.returncode != 0:
            detail = self._compact_text(completed.stderr) or self._compact_text(completed.stdout)
            if not detail:
                detail = f"codex exec failed with exit code {completed.returncode}"
            raise CodexProviderError(detail)

        response_text = file_output or completed.stdout
        if not response_text.strip():
            response_text = completed.stderr
        if not response_text.strip():
            raise CodexProviderError("codex exec returned an empty response")
        return response_text

    def _build_command(self) -> list[str]:
        return [
            self._codex_bin,
            "exec",
            "--model",
            self.model,
            "--skip-git-repo-check",
            "--color",
            "never",
            "--ephemeral",
        ]

    def _compose_prompt(self, prompt: str, *, system_prompt: str | None) -> str:
        if not system_prompt:
            return prompt
        return (
            "System instructions:\n"
            f"{system_prompt.strip()}\n\n"
            "User request:\n"
            f"{prompt.strip()}\n"
        )

    def _extract_json_payload(self, response_text: str) -> object:
        normalized = self._strip_code_fence(response_text).strip()
        try:
            return json.loads(normalized)
        except JSONDecodeError:
            decoder = JSONDecoder()
            candidate: tuple[int, object] | None = None
            for index, char in enumerate(normalized):
                if char not in "{[":
                    continue
                try:
                    parsed, consumed = decoder.raw_decode(normalized[index:])
                except JSONDecodeError:
                    continue
                if candidate is None or consumed > candidate[0]:
                    candidate = (consumed, parsed)
            if candidate is None:
                preview = self._compact_text(normalized)[:200]
                raise CodexProviderError(
                    f"codex exec did not return valid JSON: {preview}"
                ) from None
            return candidate[1]

    def _strip_code_fence(self, text: str) -> str:
        stripped = text.strip()
        if not stripped.startswith("```"):
            return stripped
        lines = stripped.splitlines()
        if len(lines) < 3:
            return stripped
        if not lines[-1].strip().startswith("```"):
            return stripped
        return "\n".join(lines[1:-1])

    def _compact_text(self, value: str) -> str:
        return " ".join(part for part in value.split() if part)

    def _read_response_path(self, response_path: Path) -> str:
        try:
            return response_path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def _cleanup_response_path(self, response_path: Path) -> None:
        try:
            response_path.unlink()
        except OSError:
            pass

    def _remaining_timeout(self, deadline: float) -> float:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError
        return remaining

    def _terminate_process(self, process: asyncio.subprocess.Process) -> None:
        if process.returncode is None:
            process.kill()
