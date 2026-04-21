from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from codemesh.execution.codex_adapter import (
    DEFAULT_TEST_COMMAND,
    _build_subprocess_env,
    _build_test_subprocess_env,
    _invoke_codex,
    _is_ignored_changed_path,
    _looks_like_repo_test_target,
    _path_matches_rule,
    _purge_test_runtime_artifacts,
    _resolve_test_command,
    _run_declared_tests,
    _snapshot_rules,
    build_codex_prompt,
    classify_changed_paths,
    collect_changed_paths,
    parse_execution_envelope,
    run_codex_adapter,
)
from codemesh.execution.models import ExecutorMode
from codemesh.planning import (
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    TaskContract,
    Traceability,
)


def build_contract(task_id: str = "T-1") -> TaskContract:
    return TaskContract(
        task_id=task_id,
        title="bootstrap skeleton",
        goal="create package skeleton",
        module="app",
        scope_description=(
            "Create the app package skeleton and keep execution concerns "
            "out of this task."
        ),
        tests=("tests/app/test_bootstrap.py",),
        docs=("src/codemesh/app/PROCESS.md", "src/codemesh/app/README.md"),
        acceptance=("tests pass",),
        filesystem_scope=FilesystemScope(
            owned_paths=("src/codemesh/app/",),
            readable_paths=("src/codemesh/shared/",),
        ),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref="option_memo_v1.md",
            architecture_module="app",
            acceptance_criteria_refs=("criterion_1",),
            decision_rationale="bootstrap first",
        ),
        execution_protocol=ExecutionProtocol(process_doc_path="src/codemesh/app/PROCESS.md"),
    )


def test_parse_execution_envelope_accepts_v1_payload() -> None:
    contract = build_contract()
    payload = {
        "protocol_version": "codemesh.execution.v1",
        "executor": "codex_cli",
        "request": {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": ".",
        },
        "scope": {
            "owned_paths": ["src/codemesh/app/"],
            "readable_paths": ["src/codemesh/shared/"],
            "forbidden_paths": [],
            "docs": ["src/codemesh/app/PROCESS.md"],
            "tests": ["tests/app/"],
            "inputs": [],
            "outputs": [],
        },
    }

    envelope = parse_execution_envelope(payload)

    assert envelope.request.task_id == "T-1"
    assert envelope.request.mode == ExecutorMode.BUILD
    assert envelope.scope.owned_paths == ("src/codemesh/app/",)


def test_parse_execution_envelope_accepts_raw_request_payload() -> None:
    contract = build_contract()
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }

    envelope = parse_execution_envelope(payload)

    assert envelope.request.task_id == "T-1"
    assert envelope.scope.owned_paths == contract.filesystem_scope.owned_paths
    assert envelope.scope.docs == contract.docs


def test_build_codex_prompt_contains_scope_and_cycle() -> None:
    contract = build_contract()
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }
    envelope = parse_execution_envelope(payload)

    prompt = build_codex_prompt(envelope)

    assert "Task ID: T-1" in prompt
    assert "Owned paths (writable):" in prompt
    assert "Approved artifact refs:" in prompt
    assert "- peer chat context is forbidden" in prompt
    assert "cycle: implement_test_document" in prompt
    assert "Do not execute the declared test commands yourself." in prompt
    assert "Preserve existing tested semantics" in prompt
    assert "do not replace it with a parallel abstraction" in prompt


def test_build_codex_prompt_adds_verify_mode_guidance() -> None:
    contract = build_contract().model_copy(update={"title": "verify app approved slice"})
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "verify",
        "codebase_root": ".",
    }
    envelope = parse_execution_envelope(payload)

    prompt = build_codex_prompt(envelope)

    assert "Mode: verify" in prompt
    assert "Treat this as a verification pass" in prompt
    assert "Source implementation is read-only" in prompt


def test_classify_changed_paths_identifies_scope_violations() -> None:
    contract = build_contract().model_copy(
        update={
            "docs": ("src/codemesh/app/PROCESS.md",),
        }
    )
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }
    envelope = parse_execution_envelope(payload)
    changed = (
        "src/codemesh/app/service.py",
        "src/codemesh/app/PROCESS.md",
        "src/codemesh/shared/escape.py",
    )

    changed_files, docs_updated, violations = classify_changed_paths(
        changed_paths=changed,
        envelope=envelope,
    )

    assert changed_files == ("src/codemesh/app/service.py", "src/codemesh/app/PROCESS.md")
    assert docs_updated == ("src/codemesh/app/PROCESS.md",)
    assert violations == ("src/codemesh/shared/escape.py",)


def test_classify_changed_paths_ignores_python_runtime_cache(tmp_path: Path) -> None:
    root = tmp_path
    cache_dir = root / "src/codemesh/shared/__pycache__"
    cache_dir.mkdir(parents=True)
    (cache_dir / "cache.cpython-312.pyc").write_bytes(b"cache")

    changed_paths = collect_changed_paths(
        codebase_root=root,
        tracked_rules=("src/codemesh/shared/",),
        before_snapshot={},
    )

    assert changed_paths == ()


def test_path_rule_matching_handles_prefix_and_exact() -> None:
    assert _path_matches_rule("src/codemesh/app/a.py", "src/codemesh/app/")
    assert _path_matches_rule("src/codemesh/app/PROCESS.md", "src/codemesh/app/PROCESS.md")
    assert not _path_matches_rule("src/codemesh/shared/a.py", "src/codemesh/app/")


def test_snapshot_rules_tracks_create_modify_delete(tmp_path: Path) -> None:
    root = tmp_path
    app_dir = root / "src/codemesh/app"
    app_dir.mkdir(parents=True)
    file_path = app_dir / "service.py"
    file_path.write_text("a = 1\n", encoding="utf-8")
    rules = ("src/codemesh/app/",)

    first = _snapshot_rules(root, rules)
    file_path.write_text("a = 2\n", encoding="utf-8")
    second = _snapshot_rules(root, rules)
    file_path.unlink()
    third = _snapshot_rules(root, rules)

    assert first != second
    assert second != third


def test_run_declared_tests_uses_temp_snapshot(tmp_path: Path, monkeypatch) -> None:
    workspace_root = tmp_path / "workspace"
    app_dir = workspace_root / "src/codemesh/app"
    app_dir.mkdir(parents=True)
    readme = app_dir / "README.md"
    readme.write_text("original\n", encoding="utf-8")
    live_venv = workspace_root / ".venv" / "bin"
    live_venv.mkdir(parents=True)
    (live_venv / "python").write_text("live\n", encoding="utf-8")
    contract = build_contract()
    envelope = parse_execution_envelope(
        {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": str(workspace_root),
        }
    )
    captured: dict[str, Any] = {}

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        cwd = Path(kwargs["cwd"])
        captured["cwd"] = cwd
        captured["env"] = kwargs["env"]
        (cwd / "src/codemesh/app/README.md").write_text("mutated\n", encoding="utf-8")
        (cwd / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
        (cwd / ".venv" / "bin" / "python").write_text("snapshot\n", encoding="utf-8")
        return subprocess.CompletedProcess(args[0], 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    outcomes = _run_declared_tests(envelope, environment={})

    assert outcomes[0].passed is True
    assert captured["cwd"] != workspace_root
    assert captured["cwd"].name == workspace_root.name
    assert captured["env"]["PYTHONPATH"] == (captured["cwd"] / "src").as_posix()
    assert captured["env"]["UV_PROJECT_ENVIRONMENT"] == ".venv"
    assert readme.read_text(encoding="utf-8") == "original\n"
    assert (live_venv / "python").read_text(encoding="utf-8") == "live\n"


def test_workspace_metadata_path_is_ignored_for_scope_diff() -> None:
    assert _is_ignored_changed_path(".codemesh-workspace.json")
    assert _is_ignored_changed_path("mission-1.codemesh-workspace.finalized.json")


def test_purge_test_runtime_artifacts_removes_workspace_venv(tmp_path: Path) -> None:
    workspace_root = tmp_path / "workspace"
    venv_root = workspace_root / ".venv" / "bin"
    cache_root = workspace_root / ".pytest_cache"
    venv_root.mkdir(parents=True)
    cache_root.mkdir(parents=True)
    (venv_root / "python").write_text("stub\n", encoding="utf-8")

    _purge_test_runtime_artifacts(workspace_root)

    assert not (workspace_root / ".venv").exists()
    assert not cache_root.exists()


def test_invoke_codex_always_passes_model_flag(
    monkeypatch,
    tmp_path: Path,
) -> None:
    contract = build_contract()
    envelope = parse_execution_envelope(
        {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": str(tmp_path),
        }
    )
    captured: dict[str, Any] = {}

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        command = args[0]
        message_path = Path(command[command.index("--output-last-message") + 1])
        message_path.write_text("done", encoding="utf-8")
        captured["command"] = command
        captured["input"] = kwargs["input"]
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    _invoke_codex(envelope, environment={})

    assert captured["command"][:4] == ["codex", "exec", "--skip-git-repo-check", "--color"]
    assert "--ephemeral" in captured["command"]
    assert "--model" in captured["command"]
    assert captured["command"][captured["command"].index("--model") + 1] == "gpt-5-codex"
    assert "CODEX_HOME" in captured["env"]
    assert captured["env"]["PYTHONDONTWRITEBYTECODE"] == "1"


def test_invoke_codex_prefers_environment_model(
    monkeypatch,
    tmp_path: Path,
) -> None:
    contract = build_contract()
    envelope = parse_execution_envelope(
        {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": str(tmp_path),
        }
    )
    captured: dict[str, Any] = {}

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        command = args[0]
        message_path = Path(command[command.index("--output-last-message") + 1])
        message_path.write_text("done", encoding="utf-8")
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    _invoke_codex(envelope, environment={"CODEMESH_CODEX_MODEL": "gpt-custom"})

    assert "--ephemeral" in captured["command"]
    assert captured["command"][captured["command"].index("--model") + 1] == "gpt-custom"
    assert "CODEX_HOME" in captured["env"]
    assert captured["env"]["PYTHONDONTWRITEBYTECODE"] == "1"


def test_build_subprocess_env_preserves_explicit_setting(monkeypatch) -> None:
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "0")

    env = _build_subprocess_env({"PYTHONDONTWRITEBYTECODE": "0"})

    assert env["PYTHONDONTWRITEBYTECODE"] == "0"


def test_build_subprocess_env_clears_parent_virtualenv_markers(monkeypatch) -> None:
    monkeypatch.setenv("VIRTUAL_ENV", "/tmp/outer/.venv")
    monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "/tmp/outer/project/.venv")
    monkeypatch.setenv("PYTHONPATH", "/tmp/outer/src")

    env = _build_subprocess_env(
        {
            "VIRTUAL_ENV": "/tmp/explicit/.venv",
            "UV_RUN_RECURSION_DEPTH": "2",
            "UV_PROJECT_ENVIRONMENT": "/tmp/explicit/project/.venv",
            "PYTHONPATH": "/tmp/explicit/src",
        }
    )

    assert "VIRTUAL_ENV" not in env
    assert "UV_RUN_RECURSION_DEPTH" not in env
    assert "UV_PROJECT_ENVIRONMENT" not in env
    assert "PYTHONPATH" not in env


def test_build_test_subprocess_env_binds_snapshot_pythonpath(tmp_path: Path) -> None:
    codebase_root = tmp_path / "workspace"
    (codebase_root / "src").mkdir(parents=True)

    env = _build_test_subprocess_env({}, codebase_root=codebase_root)

    assert env["PYTHONPATH"] == (codebase_root / "src").as_posix()
    assert env["UV_CACHE_DIR"] == (codebase_root / ".uv-cache").as_posix()
    assert env["UV_PROJECT_ENVIRONMENT"] == ".venv"


def test_run_codex_adapter_fails_when_no_delivery_evidence_is_written(
    monkeypatch,
    tmp_path: Path,
) -> None:
    contract = build_contract()
    envelope = parse_execution_envelope(
        {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": str(tmp_path),
        }
    )

    monkeypatch.setattr(
        "codemesh.execution.codex_adapter._invoke_codex",
        lambda envelope, environment: type(
            "Result",
            (),
            {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "last_message": "could not edit files",
            },
        )(),
    )
    monkeypatch.setattr(
        "codemesh.execution.codex_adapter.collect_changed_paths",
        lambda **kwargs: (),
    )

    def fail_if_tests_run(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("declared tests should not run when no delivery evidence exists")

    monkeypatch.setattr(
        "codemesh.execution.codex_adapter._run_declared_tests",
        fail_if_tests_run,
    )

    report = run_codex_adapter(envelope=envelope, environment={})

    assert report.status.value == "failed"
    assert report.retry_directive is not None
    assert report.changed_files == ()
    assert report.docs_updated == ()
    assert "no delivery evidence was written" in report.summary


def test_resolve_test_command_treats_missing_repo_path_as_pytest_target(tmp_path: Path) -> None:
    command = _resolve_test_command(
        "tests/shell_mission_watch_signal_view/",
        codebase_root=tmp_path,
    )

    assert command == (*DEFAULT_TEST_COMMAND, "tests/shell_mission_watch_signal_view/")
    assert "--extra" in command
    assert "dev" in command
    assert "--import-mode=importlib" in command


def test_looks_like_repo_test_target_detects_repo_relative_paths() -> None:
    assert _looks_like_repo_test_target("tests/module_x/")
    assert _looks_like_repo_test_target("tests/module_x/test_cli.py")
    assert _looks_like_repo_test_target("src/codemesh/api/test_contract.py")
    assert not _looks_like_repo_test_target("pytest")
