from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from codemesh.execution import (
    WORKSPACE_METADATA_FILENAME,
    WORKSPACE_TOMBSTONE_SUFFIX,
    WorkspaceLifecycleStatus,
    WorkspaceMergeBlockReason,
    WorkspaceMergeConflictError,
    WorkspaceMode,
    WorkspaceRecoveryAction,
    WorkspaceRecoveryCommand,
    WorkspaceRecoveryError,
    WorkspaceRecoveryState,
    cleanup_task_workspace,
    execute_workspace_recovery_action,
    is_git_repository,
    mark_task_workspace,
    mark_task_workspace_merge_blocked,
    merge_task_workspace,
    prepare_task_workspace,
    read_task_workspace_record,
)
from codemesh.execution import workspace as workspace_module


def test_prepare_task_workspace_copies_project_without_managed_state(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (project_root / ".codemesh").mkdir()
    (project_root / ".codemesh" / "state.json").write_text("{}", encoding="utf-8")
    (project_root / ".git").mkdir()
    (project_root / ".git" / "config").write_text("[core]\n", encoding="utf-8")

    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/app.py",),
        merge_strategy="task_branch",
        target_branch="main",
        branch_name="task/task-1",
    )

    metadata = json.loads((workspace / WORKSPACE_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert (workspace / "src" / "app.py").exists()
    assert not (workspace / ".codemesh").exists()
    assert not (workspace / ".git").exists()
    assert metadata["mission_id"] == "mission-1"
    assert metadata["task_id"] == "task-1"
    assert metadata["project_root"] == str(project_root.resolve())
    assert metadata["owned_paths"] == ["src/app.py"]
    assert metadata["base_snapshot"]["src/app.py"]
    assert metadata["merge_strategy"] == "task_branch"
    assert metadata["target_branch"] == "main"
    assert metadata["branch_name"] == "task/task-1"
    assert metadata["workspace_mode"] == WorkspaceMode.COPY.value
    assert metadata["git_ref"] is None
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.ACTIVE.value
    assert metadata["workspace_exists"] is True
    assert metadata["mergeable"] is True
    assert metadata["merged_paths"] == []
    assert metadata["merge_block_reason"] is None
    assert metadata["merge_block_detail"] is None
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.OPEN.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.LIVE.value
    assert metadata["openable"] is True
    assert metadata["retry_safe"] is False
    assert metadata["cleanup_safe"] is False
    assert metadata["manual_resolution_required"] is False
    assert metadata["terminal"] is False
    assert isinstance(metadata["last_transition_at"], str)


def test_prepare_task_workspace_limits_copy_mode_to_visible_scope(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src" / "app").mkdir(parents=True)
    (project_root / "src" / "shared").mkdir(parents=True)
    (project_root / "src" / "other").mkdir(parents=True)
    (project_root / "tests" / "app").mkdir(parents=True)
    (project_root / "src" / "app" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (project_root / "src" / "shared" / "util.py").write_text("HELPER = 1\n", encoding="utf-8")
    (project_root / "src" / "other" / "__init__.py").write_text("OTHER = 1\n", encoding="utf-8")
    (project_root / "tests" / "app" / "test_app.py").write_text(
        "def test_app():\n    assert True\n",
        encoding="utf-8",
    )
    (project_root / "README.md").write_text("# app\n", encoding="utf-8")
    (project_root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/app/",),
        managed_paths=("src/app/", "README.md"),
        readable_paths=("src/shared/",),
        docs=("README.md",),
        tests=("tests/app/",),
    )
    metadata = json.loads((workspace / WORKSPACE_METADATA_FILENAME).read_text(encoding="utf-8"))

    assert (workspace / "src" / "app" / "__init__.py").exists()
    assert (workspace / "src" / "shared" / "util.py").exists()
    assert (workspace / "tests" / "app" / "test_app.py").exists()
    assert (workspace / "README.md").exists()
    assert (workspace / "pyproject.toml").exists()
    assert not (workspace / "src" / "other" / "__init__.py").exists()
    assert metadata["managed_paths"] == ["src/app/", "README.md"]
    assert metadata["visible_paths"] == [
        "src/app/",
        "src/shared/",
        "README.md",
        "tests/app/",
        "pyproject.toml",
    ]


def test_prepare_task_workspace_expands_internal_python_dependencies(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src" / "codemesh" / "qa").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "execution").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "other").mkdir(parents=True)
    (project_root / "tests" / "qa").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "qa" / "__init__.py").write_text(
        "from codemesh.qa.models import EXECUTION_STATUS\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "qa" / "models.py").write_text(
        "from codemesh.execution.models import ExecutionStatus\n"
        "EXECUTION_STATUS = ExecutionStatus.SUCCEEDED\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "execution" / "__init__.py").write_text(
        "from codemesh.execution.models import ExecutionStatus\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "execution" / "models.py").write_text(
        "from enum import StrEnum\n"
        "class ExecutionStatus(StrEnum):\n"
        "    SUCCEEDED = 'succeeded'\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "other" / "__init__.py").write_text(
        "OTHER = 1\n",
        encoding="utf-8",
    )
    (project_root / "tests" / "qa" / "test_qa.py").write_text(
        "from codemesh.qa import EXECUTION_STATUS\n"
        "def test_execution_status():\n"
        "    assert EXECUTION_STATUS == 'succeeded'\n",
        encoding="utf-8",
    )
    (project_root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/codemesh/qa/", "tests/qa/"),
        readable_paths=(),
        docs=(),
        tests=("tests/qa/",),
    )
    metadata = json.loads((workspace / WORKSPACE_METADATA_FILENAME).read_text(encoding="utf-8"))

    assert "src/codemesh/execution/" in metadata["visible_paths"]
    assert (workspace / "src" / "codemesh" / "execution" / "models.py").exists()
    assert not (workspace / "src" / "codemesh" / "other" / "__init__.py").exists()

    completed = subprocess.run(
        (sys.executable, "-c", "import codemesh.qa"),
        cwd=workspace,
        env={**os.environ, "PYTHONPATH": str(workspace / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_merge_task_workspace_rejects_stale_workspace(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src" / "app").mkdir(parents=True)
    target = project_root / "src" / "app" / "__init__.py"
    target.write_text("VALUE = 'before'\n", encoding="utf-8")
    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/app/",),
        merge_strategy="task_branch",
        target_branch="main",
        branch_name="task/task-1",
    )
    target.write_text("VALUE = 'drifted'\n", encoding="utf-8")

    with pytest.raises(WorkspaceMergeConflictError):
        merge_task_workspace(
            project_root=project_root,
            workspace_root=workspace,
            owned_paths=("src/app/",),
        )
    metadata = read_task_workspace_record(workspace)
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert metadata["mergeable"] is False
    assert metadata["merge_block_reason"] == WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED.value
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.RETRY.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.RETRYABLE.value
    assert metadata["openable"] is True
    assert metadata["retry_safe"] is True
    assert metadata["manual_resolution_required"] is False


def test_merge_task_workspace_copies_owned_paths_back_to_project_root(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / "workspace"
    (project_root / "src" / "app").mkdir(parents=True)
    (workspace_root / "src" / "app").mkdir(parents=True)
    project_target = project_root / "src" / "app" / "__init__.py"
    workspace_target = workspace_root / "src" / "app" / "__init__.py"
    project_target.write_text("VALUE = 'before'\n", encoding="utf-8")
    workspace_target.write_text("VALUE = 'after'\n", encoding="utf-8")

    merged_paths = merge_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app/",),
    )
    metadata = read_task_workspace_record(workspace_root)

    assert merged_paths == ("src/app/",)
    assert project_target.read_text(encoding="utf-8") == "VALUE = 'after'\n"
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert metadata["mergeable"] is False
    assert metadata["merged_paths"] == ["src/app/"]
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.CLEANUP.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.CLEANUP_READY.value
    assert metadata["cleanup_safe"] is True
    assert metadata["terminal"] is False


def test_merge_task_workspace_copies_managed_docs_back_to_project_root(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / "workspace"
    (project_root / "src").mkdir(parents=True)
    (workspace_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("VALUE = 'before'\n", encoding="utf-8")
    (workspace_root / "src" / "app.py").write_text("VALUE = 'after'\n", encoding="utf-8")
    (project_root / "README.md").write_text("# before\n", encoding="utf-8")
    (workspace_root / "README.md").write_text("# after\n", encoding="utf-8")

    merged_paths = merge_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app.py",),
        managed_paths=("src/app.py", "README.md"),
    )

    assert merged_paths == ("src/app.py", "README.md")
    assert (project_root / "src" / "app.py").read_text(encoding="utf-8") == "VALUE = 'after'\n"
    assert (project_root / "README.md").read_text(encoding="utf-8") == "# after\n"


def test_is_git_repository_returns_true_when_git_reports_repo(tmp_path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()

    def fake_run_git_command(root, *args):
        assert root == project_root.resolve()
        assert args == ("rev-parse", "--show-toplevel")
        return subprocess.CompletedProcess(
            args=("git",),
            returncode=0,
            stdout=str(project_root),
            stderr="",
        )

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    assert is_git_repository(project_root) is True


def test_prepare_task_workspace_uses_git_worktree_when_repository_is_available(
    tmp_path,
    monkeypatch,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    recorded_calls: list[tuple[object, tuple[str, ...]]] = []

    def fake_run_git_command(root, *args):
        recorded_calls.append((root, args))
        if args == ("rev-parse", "--show-toplevel"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout=str(project_root),
                stderr="",
            )
        expected_worktree = workspace_root / "mission-1" / "task-1"
        if args[:4] == ("worktree", "add", "--detach", str(expected_worktree)):
            target = workspace_root / "mission-1" / "task-1"
            target.mkdir(parents=True, exist_ok=True)
            (target / "src").mkdir(parents=True, exist_ok=True)
            (target / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("switch", "-c", "task/task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("sparse-checkout", "init", "--no-cone"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("sparse-checkout", "set", "--no-cone", "src/app.py"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git command: {args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/app.py",),
        merge_strategy="task_branch",
        target_branch="main",
        branch_name="task/task-1",
    )

    metadata = json.loads((workspace / WORKSPACE_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert metadata["workspace_mode"] == WorkspaceMode.GIT_WORKTREE.value
    assert metadata["git_ref"] == "main"
    assert any(args[0] == "worktree" for _, args in recorded_calls)
    assert any(args[0] == "switch" for _, args in recorded_calls)
    assert any(args[:2] == ("sparse-checkout", "init") for _, args in recorded_calls)
    assert any(args[:2] == ("sparse-checkout", "set") for _, args in recorded_calls)
    assert metadata["visible_paths"] == ["src/app.py"]


def test_prepare_task_workspace_falls_back_to_copy_when_sparse_checkout_fails(
    tmp_path,
    monkeypatch,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    (project_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (project_root / "src" / "other.py").write_text("print('other')\n", encoding="utf-8")
    recorded_calls: list[tuple[object, tuple[str, ...]]] = []

    def fake_run_git_command(root, *args):
        recorded_calls.append((root, args))
        if args == ("rev-parse", "--show-toplevel"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout=str(project_root),
                stderr="",
            )
        expected_worktree = workspace_root / "mission-1" / "task-1"
        if args[:4] == ("worktree", "add", "--detach", str(expected_worktree)):
            target = workspace_root / "mission-1" / "task-1"
            target.mkdir(parents=True, exist_ok=True)
            (target / "src").mkdir(parents=True, exist_ok=True)
            (target / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (target / "src" / "other.py").write_text("print('other')\n", encoding="utf-8")
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("switch", "-c", "task/task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("sparse-checkout", "init", "--no-cone"):
            raise subprocess.CalledProcessError(
                returncode=1,
                cmd=("git",),
                stderr="sparse init failed",
            )
        if args == ("worktree", "remove", "--force", str(expected_worktree)):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("branch", "-D", "task/task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git command: {args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    workspace = prepare_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        mission_id="mission-1",
        task_id="task-1",
        owned_paths=("src/app.py",),
        merge_strategy="task_branch",
        target_branch="main",
        branch_name="task/task-1",
    )

    metadata = json.loads((workspace / WORKSPACE_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert metadata["workspace_mode"] == WorkspaceMode.COPY.value
    assert metadata["git_ref"] is None
    assert (workspace / "src" / "app.py").exists()
    assert not (workspace / "src" / "other.py").exists()
    assert any(args[:2] == ("sparse-checkout", "init") for _, args in recorded_calls)
    assert any(args[:2] == ("worktree", "remove") for _, args in recorded_calls)


def test_merge_task_workspace_aborts_failed_git_merge(tmp_path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "task_id": "task-1",
                "branch_name": "task/task-1",
                "target_branch": "main",
                "workspace_mode": WorkspaceMode.GIT_WORKTREE.value,
                "base_snapshot": {},
            }
        ),
        encoding="utf-8",
    )
    recorded_calls: list[tuple[object, tuple[str, ...]]] = []

    def fake_run_git_command(root, *args):
        recorded_calls.append((root, args))
        if root == workspace_root and args == ("status", "--short"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout=" M src/app.py\n",
                stderr="",
            )
        if root == workspace_root and args == ("add", "-A", "--", "src/app.py"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if root == workspace_root and args == ("diff", "--cached", "--name-only"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="src/app.py\n",
                stderr="",
            )
        if root == workspace_root and args == ("commit", "-m", "CodeMesh task merge for task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if root == project_root and args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="main\n",
                stderr="",
            )
        if root == project_root and args == ("merge-base", "main", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="base-sha\n",
                stderr="",
            )
        if root == project_root and args == ("rev-parse", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="head-sha\n",
                stderr="",
            )
        if root == project_root and args == ("merge", "--no-ff", "--no-edit", "task/task-1"):
            raise subprocess.CalledProcessError(
                returncode=1,
                cmd=("git",),
                stderr="merge conflict",
            )
        if root == project_root and args == ("merge", "--abort"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git command: root={root} args={args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    with pytest.raises(WorkspaceMergeConflictError, match="merge conflict"):
        merge_task_workspace(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=("src/app.py",),
        )
    metadata = read_task_workspace_record(workspace_root)

    assert (project_root, ("merge", "--abort")) in recorded_calls
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert metadata["mergeable"] is False
    assert metadata["merge_block_reason"] == WorkspaceMergeBlockReason.GIT_MERGE_FAILED.value
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.MANUAL_RESOLUTION.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.MANUAL_INTERVENTION.value
    assert metadata["retry_safe"] is False
    assert metadata["manual_resolution_required"] is True


def test_merge_task_workspace_uses_git_merge_for_git_worktree(tmp_path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    workspace_root.mkdir(parents=True)
    metadata_path = workspace_root / WORKSPACE_METADATA_FILENAME
    metadata_path.write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "project_root": str(project_root),
                "workspace_root": str(workspace_root),
                "owned_paths": ["src/app.py"],
                "base_snapshot": {},
                "merge_strategy": "task_branch",
                "target_branch": "main",
                "branch_name": "task/task-1",
                "workspace_mode": WorkspaceMode.GIT_WORKTREE.value,
                "git_ref": "main",
            }
        ),
        encoding="utf-8",
    )
    recorded_calls: list[tuple[object, tuple[str, ...]]] = []

    def fake_run_git_command(root, *args):
        recorded_calls.append((root, args))
        if args == ("status", "--short"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout=" M src/app.py\n?? .codemesh-workspace.json\n",
                stderr="",
            )
        if args == ("add", "-A", "--", "src/app.py"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("diff", "--cached", "--name-only"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="src/app.py\n",
                stderr="",
            )
        if args == ("commit", "-m", "CodeMesh task merge for task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="main\n",
                stderr="",
            )
        if args == ("merge-base", "main", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="base-commit\n",
                stderr="",
            )
        if args == ("rev-parse", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="task-commit\n",
                stderr="",
            )
        if args == ("merge", "--no-ff", "--no-edit", "task/task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git command: {args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    merged_paths = merge_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app.py",),
    )
    metadata = read_task_workspace_record(workspace_root)

    assert merged_paths == ("src/app.py",)
    assert any(
        args == ("merge", "--no-ff", "--no-edit", "task/task-1")
        for _, args in recorded_calls
    )
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert metadata["mergeable"] is False
    assert metadata["merged_paths"] == ["src/app.py"]


def test_mark_task_workspace_updates_lifecycle_without_cleanup(tmp_path) -> None:
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "workspace_root": str(workspace_root),
                "workspace_mode": WorkspaceMode.COPY.value,
                "lifecycle_status": WorkspaceLifecycleStatus.ACTIVE.value,
                "workspace_exists": True,
                "merged_paths": [],
            }
        ),
        encoding="utf-8",
    )

    metadata = mark_task_workspace(
        workspace_root=workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.MERGED,
        merged_paths=("src/app.py",),
        reason="merge_completed",
    )

    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert metadata["workspace_exists"] is True
    assert metadata["mergeable"] is False
    assert metadata["merged_paths"] == ["src/app.py"]
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.CLEANUP.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.CLEANUP_READY.value
    assert metadata["cleanup_safe"] is True
    assert metadata["manual_resolution_required"] is False
    assert read_task_workspace_record(workspace_root)["finalized_reason"] == "merge_completed"


def test_mark_task_workspace_merge_blocked_writes_structured_reason(tmp_path) -> None:
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    workspace_root.mkdir(parents=True)

    metadata = mark_task_workspace_merge_blocked(
        workspace_root=workspace_root,
        reason=WorkspaceMergeBlockReason.OUT_OF_SCOPE_CHANGES,
        detail="workspace changed files outside owned_paths: src/other.py",
    )

    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert metadata["workspace_exists"] is True
    assert metadata["mergeable"] is False
    assert (
        metadata["merge_block_reason"]
        == WorkspaceMergeBlockReason.OUT_OF_SCOPE_CHANGES.value
    )
    assert metadata["merge_block_detail"] == (
        "workspace changed files outside owned_paths: src/other.py"
    )
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.MANUAL_RESOLUTION.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.MANUAL_INTERVENTION.value
    assert metadata["openable"] is True
    assert metadata["retry_safe"] is False
    assert metadata["manual_resolution_required"] is True


def test_merge_task_workspace_rejects_non_active_workspace(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "workspace_root": str(workspace_root),
                "workspace_mode": WorkspaceMode.COPY.value,
                "lifecycle_status": WorkspaceLifecycleStatus.MERGED.value,
                "workspace_exists": True,
                "merged_paths": ["src/app.py"],
                "base_snapshot": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(WorkspaceMergeConflictError, match="not active"):
        merge_task_workspace(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=("src/app.py",),
        )


def test_merge_task_workspace_rejects_git_merge_when_target_branch_is_not_checked_out(
    tmp_path,
    monkeypatch,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    workspace_root.mkdir(parents=True)
    metadata_path = workspace_root / WORKSPACE_METADATA_FILENAME
    metadata_path.write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "project_root": str(project_root),
                "workspace_root": str(workspace_root),
                "owned_paths": ["src/app.py"],
                "base_snapshot": {},
                "merge_strategy": "task_branch",
                "target_branch": "main",
                "branch_name": "task/task-1",
                "workspace_mode": WorkspaceMode.GIT_WORKTREE.value,
                "git_ref": "main",
            }
        ),
        encoding="utf-8",
    )

    def fake_run_git_command(root, *args):
        if args == ("status", "--short"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="feature/demo\n",
                stderr="",
            )
        raise AssertionError(f"unexpected git command: {args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    with pytest.raises(WorkspaceMergeConflictError, match="not checked out at project_root"):
        merge_task_workspace(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=("src/app.py",),
        )
    metadata = read_task_workspace_record(workspace_root)
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert metadata["mergeable"] is False
    assert (
        metadata["merge_block_reason"]
        == WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH.value
    )
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.RETRY.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.RETRYABLE.value
    assert metadata["retry_safe"] is True
    assert metadata["manual_resolution_required"] is False


def test_cleanup_task_workspace_removes_copy_workspace_idempotently(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    (workspace_root / "src").mkdir()
    (workspace_root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "workspace_mode": WorkspaceMode.COPY.value,
                "branch_name": None,
            }
        ),
        encoding="utf-8",
    )

    removed = cleanup_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
    )
    removed_again = cleanup_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
    )
    tombstone = workspace_root.parent / f"{workspace_root.name}{WORKSPACE_TOMBSTONE_SUFFIX}"
    tombstone_metadata = read_task_workspace_record(workspace_root)

    assert removed is True
    assert removed_again is False
    assert not workspace_root.exists()
    assert tombstone.exists()
    assert tombstone_metadata["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value
    assert tombstone_metadata["workspace_exists"] is False
    assert tombstone_metadata["mergeable"] is False
    assert tombstone_metadata["recovery_action"] == WorkspaceRecoveryAction.NONE.value
    assert tombstone_metadata["recovery_state"] == WorkspaceRecoveryState.FINALIZED.value
    assert tombstone_metadata["openable"] is False
    assert tombstone_metadata["cleanup_safe"] is False
    assert tombstone_metadata["terminal"] is True


def test_cleanup_task_workspace_removes_git_worktree_and_branch(tmp_path, monkeypatch) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "workspace_mode": WorkspaceMode.GIT_WORKTREE.value,
                "branch_name": "task/task-1",
            }
        ),
        encoding="utf-8",
    )
    recorded_calls: list[tuple[object, tuple[str, ...]]] = []

    def fake_run_git_command(root, *args):
        recorded_calls.append((root, args))
        if args == ("worktree", "remove", "--force", str(workspace_root)):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        if args == ("branch", "-D", "task/task-1"):
            return subprocess.CompletedProcess(args=("git",), returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected git command: root={root} args={args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    removed = cleanup_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        drop_branch=True,
    )
    tombstone = workspace_root.parent / f"{workspace_root.name}{WORKSPACE_TOMBSTONE_SUFFIX}"
    tombstone_metadata = read_task_workspace_record(workspace_root)

    assert removed is True
    assert (
        (
            project_root.resolve(),
            ("worktree", "remove", "--force", str(workspace_root.resolve())),
        )
        in recorded_calls
    )
    assert (project_root.resolve(), ("branch", "-D", "task/task-1")) in recorded_calls
    assert not workspace_root.exists()
    assert tombstone.exists()
    assert tombstone_metadata["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value
    assert tombstone_metadata["workspace_exists"] is False
    assert tombstone_metadata["mergeable"] is False
    assert tombstone_metadata["recovery_action"] == WorkspaceRecoveryAction.NONE.value
    assert tombstone_metadata["recovery_state"] == WorkspaceRecoveryState.FINALIZED.value
    assert tombstone_metadata["openable"] is False
    assert tombstone_metadata["cleanup_safe"] is False
    assert tombstone_metadata["terminal"] is True


def test_read_task_workspace_record_backfills_recovery_fields_for_legacy_metadata(
    tmp_path,
) -> None:
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-legacy"
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "task_id": "task-legacy",
                "workspace_root": str(workspace_root),
                "lifecycle_status": WorkspaceLifecycleStatus.RETAINED.value,
                "workspace_exists": True,
                "mergeable": False,
                "merged_paths": [],
            }
        ),
        encoding="utf-8",
    )

    metadata = read_task_workspace_record(workspace_root)

    assert metadata["recovery_action"] == WorkspaceRecoveryAction.RETRY.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.RETRYABLE.value
    assert metadata["openable"] is True
    assert metadata["retry_safe"] is True
    assert metadata["cleanup_safe"] is False
    assert metadata["manual_resolution_required"] is False
    assert metadata["terminal"] is False
    assert metadata["last_transition_at"] is None


def test_execute_workspace_recovery_retry_merges_target_branch_mismatch_workspace(
    tmp_path,
    monkeypatch,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "project_root": str(project_root),
                "workspace_root": str(workspace_root),
                "owned_paths": ["src/app.py"],
                "base_snapshot": {},
                "merge_strategy": "task_branch",
                "target_branch": "main",
                "branch_name": "task/task-1",
                "workspace_mode": WorkspaceMode.GIT_WORKTREE.value,
                "git_ref": "main",
                "lifecycle_status": WorkspaceLifecycleStatus.MERGE_BLOCKED.value,
                "workspace_exists": True,
                "mergeable": False,
                "merged_paths": [],
                "merge_block_reason": WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH.value,
                "merge_block_detail": "target branch mismatch",
            }
        ),
        encoding="utf-8",
    )

    def fake_run_git_command(root, *args):
        if root == workspace_root and args == ("status", "--short"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="",
                stderr="",
            )
        if root == project_root and args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="main\n",
                stderr="",
            )
        if root == project_root and args == ("merge-base", "main", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="base-commit\n",
                stderr="",
            )
        if root == project_root and args == ("rev-parse", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="task-commit\n",
                stderr="",
            )
        if root == project_root and args == ("merge", "--no-ff", "--no-edit", "task/task-1"):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="",
                stderr="",
            )
        raise AssertionError(f"unexpected git command: root={root} args={args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    metadata = execute_workspace_recovery_action(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app.py",),
        action=WorkspaceRecoveryCommand.RETRY,
    )

    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert metadata["recovery_action"] == WorkspaceRecoveryAction.CLEANUP.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.CLEANUP_READY.value
    assert metadata["cleanup_safe"] is True


def test_execute_workspace_recovery_retry_refreshes_project_root_drifted_workspace(
    tmp_path,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    (project_root / "src" / "app").mkdir(parents=True)
    (workspace_root / "src" / "app").mkdir(parents=True)
    (project_root / "src" / "app" / "__init__.py").write_text(
        "VALUE = 'project'\n",
        encoding="utf-8",
    )
    (workspace_root / "src" / "app" / "__init__.py").write_text(
        "VALUE = 'workspace'\n",
        encoding="utf-8",
    )
    (workspace_root / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "mission_id": "mission-1",
                "task_id": "task-1",
                "project_root": str(project_root),
                "workspace_root": str(workspace_root),
                "owned_paths": ["src/app/"],
                "base_snapshot": {"src/app/__init__.py": "stale"},
                "merge_strategy": "copy",
                "target_branch": None,
                "branch_name": None,
                "workspace_mode": WorkspaceMode.COPY.value,
                "git_ref": None,
                "lifecycle_status": WorkspaceLifecycleStatus.MERGE_BLOCKED.value,
                "workspace_exists": True,
                "mergeable": False,
                "merged_paths": [],
                "merge_block_reason": WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED.value,
                "merge_block_detail": "project root drifted",
            }
        ),
        encoding="utf-8",
    )

    metadata = execute_workspace_recovery_action(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app/",),
        action="retry",
    )

    assert (project_root / "src" / "app" / "__init__.py").read_text(
        encoding="utf-8"
    ) == "VALUE = 'workspace'\n"
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert metadata["cleanup_safe"] is True


def test_execute_workspace_recovery_retry_rejects_manual_intervention_workspace(
    tmp_path,
) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    mark_task_workspace_merge_blocked(
        workspace_root=workspace_root,
        reason=WorkspaceMergeBlockReason.GIT_MERGE_FAILED,
        detail="merge conflict",
    )

    with pytest.raises(WorkspaceRecoveryError, match="retryable merge_blocked"):
        execute_workspace_recovery_action(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=("src/app.py",),
            action="retry",
        )


def test_execute_workspace_recovery_cleanup_cleans_merged_workspace(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    mark_task_workspace(
        workspace_root=workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.MERGED,
        merged_paths=("src/app.py",),
        reason="merge_completed",
    )

    metadata = execute_workspace_recovery_action(
        project_root=project_root,
        workspace_root=workspace_root,
        owned_paths=("src/app.py",),
        action=WorkspaceRecoveryCommand.CLEANUP,
    )

    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value
    assert metadata["recovery_state"] == WorkspaceRecoveryState.FINALIZED.value
    assert metadata["terminal"] is True


def test_execute_workspace_recovery_cleanup_rejects_active_workspace(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces" / "mission-1" / "task-1"
    project_root.mkdir(parents=True)
    workspace_root.mkdir(parents=True)
    mark_task_workspace(
        workspace_root=workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.ACTIVE,
    )

    with pytest.raises(WorkspaceRecoveryError, match="cleanup_ready or terminal"):
        execute_workspace_recovery_action(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=("src/app.py",),
            action="cleanup",
        )
