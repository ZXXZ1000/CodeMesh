from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from codemesh.decision.service import (
    DEFAULT_CODEX_MODEL,
    ENV_CODEX_MODEL,
    ENV_USE_LLM_DECISION,
)
from codemesh.shared.infra import codex_runtime_environment

CheckStatus = Literal["pass", "warn", "fail"]
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSY_VALUES = frozenset({"0", "false", "no", "off"})


class CommandRunner(Protocol):
    def __call__(
        self,
        command: Sequence[str],
        *,
        timeout: float | None = None,
        env: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        ...


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    label: str
    status: CheckStatus
    detail: str
    suggestion: str | None = None


@dataclass(frozen=True, slots=True)
class DoctorReport:
    checks: tuple[DoctorCheck, ...]
    codex_path: str | None = None
    codex_version: str | None = None

    @property
    def has_failures(self) -> bool:
        return any(check.status == "fail" for check in self.checks)

    @property
    def suggestions(self) -> tuple[str, ...]:
        suggestions: list[str] = []
        seen: set[str] = set()
        for check in self.checks:
            suggestion = check.suggestion
            if suggestion is None or suggestion in seen:
                continue
            suggestions.append(suggestion)
            seen.add(suggestion)
        return tuple(suggestions)


def run_doctor(
    *,
    environ: Mapping[str, str] | None = None,
    runner: CommandRunner | None = None,
) -> DoctorReport:
    active_environ = environ if environ is not None else os.environ
    active_runner = runner or _run_command

    codex_path, codex_version, codex_check = _check_codex_cli(active_runner)
    checks = [
        codex_check,
        _check_model_environment(active_environ),
        _check_llm_decision_environment(active_environ),
        _check_codex_exec(
            active_runner,
            installed=codex_path is not None,
            environ=active_environ,
        ),
    ]
    return DoctorReport(
        checks=tuple(checks),
        codex_path=codex_path,
        codex_version=codex_version,
    )


def render_doctor_report(report: DoctorReport) -> str:
    lines = ["CodeMesh 环境诊断"]
    for check in report.checks:
        lines.append(f"{_status_icon(check.status)} {check.label}: {check.detail}")

    suggestions = report.suggestions
    if suggestions:
        lines.append("")
        lines.append("修复建议")
        for suggestion in suggestions:
            lines.append(f"- {suggestion}")

    return "\n".join(lines) + "\n"


def _check_codex_cli(runner: CommandRunner) -> tuple[str | None, str | None, DoctorCheck]:
    try:
        which_result = runner(("which", "codex"))
    except OSError as exc:
        return None, None, DoctorCheck(
            label="Codex CLI",
            status="fail",
            detail=f"未安装（无法执行 which codex: {exc.strerror or exc}）",
            suggestion="请先安装 Codex CLI，并确认 `codex` 已加入 PATH。",
        )
    except subprocess.TimeoutExpired:
        return None, None, DoctorCheck(
            label="Codex CLI",
            status="fail",
            detail="未安装（which codex 执行超时）",
            suggestion="请确认 shell 环境正常，并检查 `codex` 是否已正确安装到 PATH。",
        )

    codex_path = _extract_first_line(which_result.stdout)
    if which_result.returncode != 0 or codex_path is None:
        return None, None, DoctorCheck(
            label="Codex CLI",
            status="fail",
            detail="未安装（未在 PATH 中找到 `codex`）",
            suggestion="请先安装 Codex CLI，并确认 `which codex` 能返回可执行文件路径。",
        )

    version, detail = _check_codex_version(runner)
    if version is None:
        return codex_path, None, DoctorCheck(
            label="Codex CLI",
            status="warn",
            detail=f"已安装（{detail}）",
            suggestion="请执行 `codex --version`，确认当前 CLI 可正常启动。",
        )

    return codex_path, version, DoctorCheck(
        label="Codex CLI",
        status="pass",
        detail=f"已安装 ({version})",
    )


def _check_codex_version(runner: CommandRunner) -> tuple[str | None, str]:
    try:
        version_result = runner(("codex", "--version"))
    except OSError as exc:
        return None, f"版本检查失败: {exc.strerror or exc}"
    except subprocess.TimeoutExpired:
        return None, "版本检查超时"

    version_text = _extract_first_line(version_result.stdout)
    if version_result.returncode != 0 or version_text is None:
        detail = _compact_text(version_result.stderr) or "版本未知"
        return None, detail
    return _normalize_version(version_text), version_text


def _check_model_environment(environ: Mapping[str, str]) -> DoctorCheck:
    model = environ.get(ENV_CODEX_MODEL, "").strip()
    if not model:
        return DoctorCheck(
            label=ENV_CODEX_MODEL,
            status="warn",
            detail=f"未设置（将使用默认值 {DEFAULT_CODEX_MODEL}）",
            suggestion=(
                f"如果需要固定模型，请设置 `export {ENV_CODEX_MODEL}={DEFAULT_CODEX_MODEL}`。"
            ),
        )
    return DoctorCheck(
        label=ENV_CODEX_MODEL,
        status="pass",
        detail=model,
    )


def _check_llm_decision_environment(environ: Mapping[str, str]) -> DoctorCheck:
    raw_value = environ.get(ENV_USE_LLM_DECISION, "").strip()
    normalized_value = raw_value.lower()
    if not raw_value:
        return DoctorCheck(
            label=ENV_USE_LLM_DECISION,
            status="warn",
            detail="未设置（默认 true，将使用真实 AI 决策）",
            suggestion=(
                "如需在测试或开发中显式改回规则决策，请设置 "
                f"`export {ENV_USE_LLM_DECISION}=false`。"
            ),
        )
    if normalized_value in _TRUTHY_VALUES:
        return DoctorCheck(
            label=ENV_USE_LLM_DECISION,
            status="pass",
            detail=normalized_value,
        )
    if normalized_value in _FALSY_VALUES:
        return DoctorCheck(
            label=ENV_USE_LLM_DECISION,
            status="warn",
            detail=f"{normalized_value}（将使用规则决策，仅建议用于测试或开发）",
            suggestion=(
                f"如需恢复真实 AI 主线，请设置 `export {ENV_USE_LLM_DECISION}=true`。"
            ),
        )
    return DoctorCheck(
        label=ENV_USE_LLM_DECISION,
        status="warn",
        detail=f"{raw_value}（无法识别，将按默认 true/真实 AI 处理）",
        suggestion=(
            f"请将 `{ENV_USE_LLM_DECISION}` 设为 true/false、1/0、yes/no 或 on/off。"
        ),
    )


def _check_codex_exec(
    runner: CommandRunner,
    *,
    installed: bool,
    environ: Mapping[str, str],
) -> DoctorCheck:
    if not installed:
        return DoctorCheck(
            label="Codex CLI 测试",
            status="fail",
            detail="未执行（Codex CLI 未安装）",
            suggestion="请先修复 Codex CLI 安装问题，再重新运行 `codemesh doctor`。",
        )
    try:
        model = environ.get(ENV_CODEX_MODEL, "").strip() or DEFAULT_CODEX_MODEL
        with codex_runtime_environment(environ) as runtime:
            test_result = runner(
                (
                    "codex",
                    "exec",
                    "--model",
                    model,
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "--color",
                    "never",
                    "Print ok and exit",
                ),
                timeout=30.0,
                env=runtime.env,
                cwd="/tmp",
            )
    except OSError as exc:
        return DoctorCheck(
            label="Codex CLI 测试",
            status="fail",
            detail=f"失败（无法启动 codex exec: {exc.strerror or exc}）",
            suggestion=(
                "请确认 `codex exec --model <model> --ephemeral` "
                "可在当前 shell 中直接运行。"
            ),
        )
    except subprocess.TimeoutExpired:
        return DoctorCheck(
            label="Codex CLI 测试",
            status="fail",
            detail="失败（codex exec 超时）",
            suggestion="请检查 Codex CLI 登录状态、网络可达性以及本机权限配置。",
        )

    if test_result.returncode != 0:
        detail = _compact_text(test_result.stderr) or _compact_text(test_result.stdout)
        if not detail:
            detail = f"退出码 {test_result.returncode}"
        return DoctorCheck(
            label="Codex CLI 测试",
            status="fail",
            detail=f"失败（{detail}）",
            suggestion=(
                "请手动执行 `CODEX_HOME=/tmp/codemesh-codex-home "
                "codex exec --model <model> --ephemeral "
                "\"Print ok and exit\"`，检查认证、网络和权限错误。"
            ),
        )
    return DoctorCheck(
        label="Codex CLI 测试",
        status="pass",
        detail="通过",
    )


def _run_command(
    command: Sequence[str],
    *,
    timeout: float | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        tuple(command),
        text=True,
        capture_output=True,
        check=False,
        timeout=timeout,
        env=env,
        cwd=cwd,
    )


def _status_icon(status: CheckStatus) -> str:
    if status == "pass":
        return "✅"
    if status == "warn":
        return "⚠️"
    return "❌"


def _extract_first_line(text: str) -> str | None:
    stripped = text.strip()
    if not stripped:
        return None
    return stripped.splitlines()[0].strip() or None


def _compact_text(value: str) -> str:
    return " ".join(part for part in value.split() if part)


def _normalize_version(raw_value: str) -> str:
    candidate = raw_value.strip().split()[-1]
    if candidate.startswith("v"):
        return candidate
    if candidate and candidate[0].isdigit():
        return f"v{candidate}"
    return raw_value.strip()
