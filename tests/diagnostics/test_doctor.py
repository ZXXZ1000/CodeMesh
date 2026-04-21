from __future__ import annotations

import subprocess
from collections.abc import Sequence

import pytest

from codemesh.api.cli import main
from codemesh.diagnostics import DoctorCheck, DoctorReport, run_doctor


def test_run_doctor_reports_healthy_environment() -> None:
    def fake_runner(
        command: Sequence[str],
        *,
        timeout: float | None = None,
        env=None,
        cwd=None,
    ) -> subprocess.CompletedProcess[str]:
        del timeout, env, cwd
        normalized_command = tuple(command)
        responses = {
            ("which", "codex"): subprocess.CompletedProcess(
                normalized_command,
                0,
                stdout="/usr/local/bin/codex\n",
                stderr="",
            ),
            ("codex", "--version"): subprocess.CompletedProcess(
                normalized_command,
                0,
                stdout="codex 0.117.0\n",
                stderr="",
            ),
            (
                "codex",
                "exec",
                "--model",
                "gpt-5.4",
                "--ephemeral",
                "--skip-git-repo-check",
                "--color",
                "never",
                "Print ok and exit",
            ): subprocess.CompletedProcess(
                normalized_command,
                0,
                stdout="test\n",
                stderr="",
            ),
        }
        return responses[normalized_command]

    report = run_doctor(
        environ={
            "CODEMESH_CODEX_MODEL": "gpt-5.4",
            "CODEMESH_USE_LLM_DECISION": "true",
        },
        runner=fake_runner,
    )

    assert report.codex_path == "/usr/local/bin/codex"
    assert report.codex_version == "v0.117.0"
    assert [check.status for check in report.checks] == ["pass", "pass", "pass", "pass"]
    assert report.suggestions == ()


def test_run_doctor_reports_missing_model_and_exec_failure() -> None:
    def fake_runner(
        command: Sequence[str],
        *,
        timeout: float | None = None,
        env=None,
        cwd=None,
    ) -> subprocess.CompletedProcess[str]:
        del timeout, env, cwd
        normalized_command = tuple(command)
        responses = {
            ("which", "codex"): subprocess.CompletedProcess(
                normalized_command,
                0,
                stdout="/opt/homebrew/bin/codex\n",
                stderr="",
            ),
            ("codex", "--version"): subprocess.CompletedProcess(
                normalized_command,
                0,
                stdout="0.118.0\n",
                stderr="",
            ),
            (
                "codex",
                "exec",
                "--model",
                "gpt-5.4",
                "--ephemeral",
                "--skip-git-repo-check",
                "--color",
                "never",
                "Print ok and exit",
            ): subprocess.CompletedProcess(
                normalized_command,
                1,
                stdout="",
                stderr="authentication failed",
            ),
        }
        return responses[normalized_command]

    report = run_doctor(
        environ={
            "CODEMESH_USE_LLM_DECISION": "maybe",
        },
        runner=fake_runner,
    )

    assert report.codex_version == "v0.118.0"
    assert report.checks[1].status == "warn"
    assert "默认值 gpt-5.4" in report.checks[1].detail
    assert report.checks[2].status == "warn"
    assert "按默认 true/真实 AI 处理" in report.checks[2].detail
    assert report.checks[3].status == "fail"
    assert "authentication failed" in report.checks[3].detail
    assert any("CODEMESH_CODEX_MODEL" in suggestion for suggestion in report.suggestions)


def test_cli_doctor_command_renders_report_and_returns_failure_code(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "codemesh.api.cli.run_doctor",
        lambda: DoctorReport(
            checks=(
                DoctorCheck(label="Codex CLI", status="pass", detail="已安装 (v0.117.0)"),
                DoctorCheck(
                    label="CODEMESH_CODEX_MODEL",
                    status="warn",
                    detail="未设置（将使用默认值 gpt-5.4）",
                    suggestion="请设置 `export CODEMESH_CODEX_MODEL=gpt-5.4`。",
                ),
                DoctorCheck(
                    label="CODEMESH_USE_LLM_DECISION",
                    status="pass",
                    detail="true",
                ),
                DoctorCheck(
                    label="Codex CLI 测试",
                    status="fail",
                    detail="失败（authentication failed）",
                    suggestion=(
                        "请执行 `CODEX_HOME=/tmp/codemesh-codex-home "
                        "codex exec --ephemeral \"echo test\"` 检查认证。"
                    ),
                ),
            ),
            codex_path="/usr/local/bin/codex",
            codex_version="v0.117.0",
        ),
    )

    exit_code = main(["doctor"])

    assert exit_code == 1
    output = capsys.readouterr().out
    assert "CodeMesh 环境诊断" in output
    assert "✅ Codex CLI: 已安装 (v0.117.0)" in output
    assert "⚠️ CODEMESH_CODEX_MODEL: 未设置（将使用默认值 gpt-5.4）" in output
    assert "❌ Codex CLI 测试: 失败（authentication failed）" in output
    assert "修复建议" in output
