from __future__ import annotations

import json
from io import StringIO

from codemesh.api.cli import _run_resume, _run_start, main
from codemesh.api.shell import InteractiveMissionShell
from codemesh.app import build_runtime


def test_interactive_start_shell_advances_into_execution_when_gate_b_is_not_ready(
    tmp_path,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    stdout = StringIO()
    commands = iter(["status", "approve", "quit"])

    exit_code = _run_start(
        "Build a user service",
        module=None,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.list_missions()[0]

    assert exit_code == 0
    assert "CodeMesh interactive shell" in stdout.getvalue()
    assert "phase: gate_a_pending" in stdout.getvalue()
    assert "phase: executing" in stdout.getvalue()
    assert "operations: total=" in stdout.getvalue()
    assert record.mission_snapshot.phase.value == "executing"
    assert record.mission_snapshot.status.value == "active"


def test_interactive_resume_shell_can_inspect_gate_packet_and_brief(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    stdout = StringIO()
    commands = iter(
        ["inspect gate_packet", "inspect brief", "approve", "inspect repository_qa", "quit"]
    )

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert '"gate": "gate_a"' in output
    assert '"artifact_type": "mission_brief"' in output
    assert (
        '"summary": "repository checks skipped because scoped paths contain no python files"'
        in output
    )
    assert '"name": "repository_scope"' in output


def test_interactive_resume_shell_can_open_workspace_when_available(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    task_id = "manual-task"
    workspace_path = state_root / "workspaces" / mission_id / task_id
    workspace_path.mkdir(parents=True)
    stdout = StringIO()
    commands = iter(["help", f"open-workspace {task_id}", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    assert "open-workspace <task_id>" in stdout.getvalue()
    assert str(workspace_path.resolve()) in stdout.getvalue()


def test_interactive_resume_shell_can_inspect_workspace_lifecycle_entries(
    tmp_path,
    capsys,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    mission_workspace_root = state_root / "workspaces" / mission_id

    active_workspace = mission_workspace_root / "active-task"
    active_workspace.mkdir(parents=True)
    (active_workspace / ".codemesh-workspace.json").write_text(
        json.dumps({"lifecycle_status": "active", "workspace_exists": True}),
        encoding="utf-8",
    )
    tombstone_path = mission_workspace_root / "cleaned-task.codemesh-workspace.finalized.json"
    tombstone_path.write_text(
        json.dumps(
            {
                "task_id": "cleaned-task",
                "workspace_root": str(mission_workspace_root / "cleaned-task"),
                "lifecycle_status": "cleaned",
                "workspace_exists": False,
                "finalized_reason": "cleanup_completed",
            }
        ),
        encoding="utf-8",
    )
    stdout = StringIO()
    commands = iter(["status", "inspect workspaces", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert "workspace_tasks: active-task(active),cleaned-task(cleaned)" in output
    assert '"task_id": "cleaned-task"' in output
    assert '"workspace_exists": false' in output


def test_interactive_resume_shell_can_inspect_operations(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    stdout = StringIO()
    commands = iter(["inspect operations", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert '"event": "execution.task.run"' in output
    assert '"module": "qa"' in output


def test_interactive_resume_shell_can_inspect_operations_summary(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    stdout = StringIO()
    commands = iter(["inspect operations_summary", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert '"total_count"' in output
    assert '"module_summaries"' in output


def test_interactive_resume_shell_can_inspect_operation_traces(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    created_payload = capsys.readouterr().out
    mission_id = json.loads(created_payload)["mission"]["mission_snapshot"]["mission_id"]
    stdout = StringIO()
    commands = iter(["inspect operations_traces", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert '"trace_id"' in output
    assert '"module_summaries"' in output


def test_interactive_resume_shell_status_and_summary_include_operations_metrics(
    tmp_path,
    capsys,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    mission_id = json.loads(capsys.readouterr().out)["mission"]["mission_snapshot"]["mission_id"]
    stdout = StringIO()
    commands = iter(["inspect operations-summary", "quit"])

    resume_exit_code = _run_resume(
        mission_id,
        project_root=str(project_root),
        state_root=str(state_root),
        executor_command=None,
        out=stdout,
        prompt_input=lambda _prompt: next(commands),
    )

    assert create_exit_code == 0
    assert resume_exit_code == 0
    output = stdout.getvalue()
    assert "operations: total=" in output
    assert '"total_count":' in output


def test_interactive_shell_hides_open_workspace_when_unavailable(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=None)
    record = runtime.mission_control_service.create_mission("Build a user service")
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
        out=StringIO(),
    )

    assert shell._workspace_command_visible() is False


def test_interactive_shell_hides_open_workspace_when_only_cleaned_tombstones_exist(
    tmp_path,
) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    mission_workspace_root = state_root / "workspaces" / record.mission_snapshot.mission_id
    mission_workspace_root.mkdir(parents=True)
    (mission_workspace_root / "task-1.codemesh-workspace.finalized.json").write_text(
        json.dumps(
            {
                "task_id": "task-1",
                "workspace_root": str(mission_workspace_root / "task-1"),
                "lifecycle_status": "cleaned",
                "workspace_exists": False,
                "finalized_reason": "cleanup_completed",
            }
        ),
        encoding="utf-8",
    )
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
        out=StringIO(),
    )

    assert shell._workspace_command_visible() is False
