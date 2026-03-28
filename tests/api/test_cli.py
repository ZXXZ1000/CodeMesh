from __future__ import annotations

import json
import sys
from io import StringIO
from pathlib import Path

import pytest

from codemesh.api.cli import (
    _resolve_executor_command,
    _resolve_runtime_roots,
    _run_drive,
    main,
)


def test_cli_auto_command_surfaces_executing_payload_when_branch_verify_fails(
    tmp_path,
    capsys,
) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["runtime"]["patch_root"] == str((Path(state_root) / "patches").resolve())
    assert payload["runtime"]["project_root"] == str(project_root.resolve())
    assert payload["runtime"]["state_root"] == str(Path(state_root).resolve())
    assert payload["runtime"]["workspace_root"] == str((Path(state_root) / "workspaces").resolve())
    assert payload["mission"]["mission_snapshot"]["phase"] == "executing"
    assert payload["mission"]["mission_snapshot"]["status"] == "active"
    assert payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert payload["acceptance"]["accepted"] is False
    assert any(
        report["status"] == "fail" for report in payload["branch_acceptance_reports"]
    )
    mission_id = payload["mission"]["mission_snapshot"]["mission_id"]
    task_id = payload["execution_reports"][0]["task_id"]
    expected_patch_path = (
        Path(state_root) / "patches" / mission_id / f"{task_id}.patch"
    ).resolve()
    assert payload["execution_reports"][0]["patch_path"] == str(
        expected_patch_path
    )
    assert payload["execution_reports"][0]["patch_empty"] is True


def test_cli_drive_command_stops_after_gate_a_when_foundation_is_not_gate_b_ready(
    tmp_path,
    capsys,
) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    exit_code = main(
        [
            "mission",
            "drive",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--gate-a",
            "approve",
            "--gate-b",
            "approve",
            "--state-root",
            state_root,
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission"]["mission_snapshot"]["phase"] == "executing"
    assert payload["mission"]["mission_snapshot"]["status"] == "active"
    assert payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert payload["acceptance"]["accepted"] is False
    assert len(payload["branch_acceptance_reports"]) == len(payload["option_memo"]["modules"])


def test_cli_drive_command_prompts_until_execution_when_gate_b_is_not_reached(
    tmp_path,
) -> None:
    stdout = StringIO()
    responses = iter(["approve"])
    project_root = tmp_path / "project"
    project_root.mkdir()

    exit_code = _run_drive(
        "Build a user service",
        module=None,
        modules=None,
        gate_a_action=None,
        gate_b_action=None,
        gate_c_action=None,
        project_root=str(project_root),
        state_root=str(tmp_path / "codemesh-state"),
        executor_command=None,
        json_output=True,
        out=stdout,
        prompt_input=lambda _prompt: next(responses),
    )

    assert exit_code == 0
    payload = json.loads(stdout.getvalue())
    assert payload["mission"]["mission_snapshot"]["status"] == "active"
    assert payload["mission"]["mission_snapshot"]["phase"] == "executing"
    assert payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert payload["task_tree"]["nodes"][0]["task_id"].endswith("-T1")


def test_cli_list_and_show_commands_read_persisted_state(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    list_exit_code = main(
        [
            "mission",
            "list",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    listed_payload = json.loads(capsys.readouterr().out)

    show_exit_code = main(
        [
            "mission",
            "show",
            mission_id,
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    shown_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert list_exit_code == 0
    assert show_exit_code == 0
    assert len(listed_payload) == 1
    assert listed_payload[0]["mission_snapshot"]["mission_id"] == mission_id
    assert shown_payload["mission"]["mission_snapshot"]["mission_id"] == mission_id


def test_cli_create_and_gate_commands_resume_persisted_mission(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    gate_a_exit_code = main(
        [
            "mission",
            "gate",
            mission_id,
            "gate_a",
            "approve",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    gate_a_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_a_exit_code == 0
    assert created_payload["mission"]["mission_snapshot"]["current_gate"] == "gate_a"
    assert gate_a_payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert gate_a_payload["mission"]["mission_snapshot"]["phase"] == "executing"
    with pytest.raises(SystemExit, match="mission is not waiting on a gate"):
        main(
            [
                "mission",
                "gate",
                mission_id,
                "gate_b",
                "approve",
                "--json",
                "--project-root",
                str(project_root),
                "--state-root",
                state_root,
            ]
        )


def test_cli_create_and_gate_preserve_module_override(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--module",
            "qa",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    gate_a_exit_code = main(
        [
            "mission",
            "gate",
            mission_id,
            "gate_a",
            "approve",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    gate_a_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_a_exit_code == 0
    assert created_payload["mission"]["planning_modules"] == ["qa"]
    assert [contract["module"] for contract in gate_a_payload["task_contracts"]] == ["qa", "qa"]
    assert len(gate_a_payload["branch_acceptance_reports"]) == 1


def test_cli_create_and_gate_preserve_modules_override(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--modules",
            "app",
            "api",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    gate_a_exit_code = main(
        [
            "mission",
            "gate",
            mission_id,
            "gate_a",
            "approve",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    gate_a_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_a_exit_code == 0
    assert created_payload["mission"]["planning_modules"] == ["app", "api"]
    assert [contract["module"] for contract in gate_a_payload["task_contracts"]] == [
        "app",
        "app",
        "api",
        "api",
    ]
    assert len(gate_a_payload["branch_acceptance_reports"]) == 2


def test_cli_gate_revise_rebuilds_decision_bundle(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    gate_revise_exit_code = main(
        [
            "mission",
            "gate",
            mission_id,
            "gate_a",
            "revise",
            "--comments",
            "Add governance policy review and execution workspace tracing.",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    revised_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_revise_exit_code == 0
    assert revised_payload["mission"]["mission_snapshot"]["phase"] == "gate_a_pending"
    assert revised_payload["mission"]["mission_snapshot"]["current_gate"] == "gate_a"
    assert revised_payload["option_memo"]["modules"] == ["app", "api", "execution", "governance"]


def test_cli_gate_package_command_reads_unified_review_payload(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    packet_exit_code = main(
        [
            "mission",
            "gate-package",
            mission_id,
            "gate_a",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    packet_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert packet_exit_code == 0
    assert packet_payload["gate"] == "gate_a"
    assert packet_payload["review_package"]["brief"]["goal"] == "Build a user service"
    assert packet_payload["artifact_refs"]["mission_brief_id"].startswith("mission_brief:")


def test_cli_inspect_command_reads_named_artifact_payload(tmp_path, capsys) -> None:
    state_root = str(tmp_path / "codemesh-state")
    project_root = tmp_path / "project"
    project_root.mkdir()

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "brief",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    inspect_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert inspect_payload["artifact_type"] == "mission_brief"
    assert inspect_payload["goal"] == "Build a user service"


def test_cli_inspect_command_reads_workspace_lifecycle_payloads(tmp_path, capsys) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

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
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]
    mission_workspace_root = state_root / "workspaces" / mission_id

    active_workspace = mission_workspace_root / "active-task"
    active_workspace.mkdir(parents=True)
    (active_workspace / ".codemesh-workspace.json").write_text(
        json.dumps({"lifecycle_status": "active", "workspace_exists": True}),
        encoding="utf-8",
    )
    (mission_workspace_root / "cleaned-task.codemesh-workspace.finalized.json").write_text(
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

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "workspaces",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    inspect_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert [item["task_id"] for item in inspect_payload] == ["active-task", "cleaned-task"]
    assert inspect_payload[1]["metadata"]["workspace_exists"] is False


def test_cli_inspect_command_reads_operations_payloads(tmp_path, capsys) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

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
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "operations",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    inspect_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert any(item["event"] == "execution.task.run" for item in inspect_payload)
    assert any(item["module"] == "qa" for item in inspect_payload)


def test_cli_inspect_command_reads_operations_summary_payloads(tmp_path, capsys) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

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
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "operations-summary",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    inspect_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert inspect_payload["total_count"] >= 1
    assert inspect_payload["succeeded_count"] >= 1


def test_cli_inspect_command_reads_operation_traces_payloads(tmp_path, capsys) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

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
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "operations-traces",
            "--json",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )
    inspect_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert inspect_payload[0]["trace_id"].startswith(f"{mission_id}:")
    assert inspect_payload[0]["total_count"] >= 1


def test_cli_defaults_state_root_to_project_local_directory(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()

    exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--json",
            "--project-root",
            str(project_root),
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    expected_patch_root = (project_root / ".codemesh" / "patches").resolve()
    assert payload["runtime"]["patch_root"] == str(expected_patch_root)
    assert payload["runtime"]["state_root"] == str((project_root / ".codemesh").resolve())
    assert payload["runtime"]["workspace_root"] == str(
        (project_root / ".codemesh" / "workspaces").resolve()
    )
    assert (project_root / ".codemesh").exists()


def test_cli_rejects_module_and_modules_together(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()

    with pytest.raises(SystemExit):
        main(
            [
                "mission",
                "create",
                "Build a user service",
                "--module",
                "app",
                "--modules",
                "api",
                "--project-root",
                str(project_root),
            ]
        )


def test_resolve_runtime_roots_defaults_state_root_under_project_root(tmp_path) -> None:
    project_root = tmp_path / "workspace"
    project_root.mkdir()

    resolved_project_root, resolved_state_root = _resolve_runtime_roots(
        project_root=str(project_root),
        state_root=None,
    )

    assert resolved_project_root == str(project_root.resolve())
    assert resolved_state_root == str((project_root / ".codemesh").resolve())


def test_resolve_executor_command_parses_shell_style_command() -> None:
    resolved = _resolve_executor_command("python -m codemesh.executor")

    assert resolved == ("python", "-m", "codemesh.executor")


def test_cli_auto_command_can_use_external_executor(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    script = (
        "import json, sys; "
        "payload = json.load(sys.stdin); "
        "json.dump({"
        "'task_id': payload['task_id'], "
        "'mode': payload['mode'], "
        "'status': 'succeeded', "
        "'summary': 'external executor completed task', "
        "'changed_files': ['src/codemesh/app/__init__.py'], "
        "'tests_run': payload['contract']['tests'], "
        "'decisions': ['used external command executor'], "
        "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
        "'unresolved_risks': []"
        "}, sys.stdout)"
    )
    executor_command = f"{sys.executable} -c {json.dumps(script)}"

    exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--executor-command",
            executor_command,
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["runtime"]["executor"] == "external_command"
    assert payload["execution_reports"][0]["summary"] == "external executor completed task"


def test_cli_auto_command_can_use_codemesh_v1_executor_protocol(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    script = (
        "import json, sys; "
        "payload = json.load(sys.stdin); "
        "request = payload['request']; "
        "json.dump({"
        "'protocol_version': payload['protocol_version'], "
        "'report': {"
        "'task_id': request['task_id'], "
        "'mode': request['mode'], "
        "'status': 'succeeded', "
        "'summary': 'codemesh v1 executor completed task', "
        "'changed_files': ['src/codemesh/app/__init__.py'], "
        "'tests_run': request['contract']['tests'], "
        "'decisions': ['used codemesh.execution.v1 envelope'], "
        "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
        "'unresolved_risks': []"
        "}"
        "}, sys.stdout)"
    )
    executor_command = f"{sys.executable} -c {json.dumps(script)}"

    exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--executor-command",
            executor_command,
            "--executor-protocol",
            "codemesh_v1",
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["runtime"]["executor"] == "external_command"
    assert payload["runtime"]["executor_protocol"] == "codemesh_v1"
    assert payload["execution_reports"][0]["summary"] == "codemesh v1 executor completed task"


def test_cli_patch_command_reads_persisted_task_patch(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    source_dir = project_root / "src"
    source_dir.mkdir(parents=True)
    (source_dir / "app.py").write_text("print('before')\n", encoding="utf-8")
    state_root = tmp_path / "codemesh-state"
    script = (
        "import json, pathlib, sys; "
        "payload = json.load(sys.stdin); "
        "target = pathlib.Path(payload['codebase_root']) / 'src' / 'app.py'; "
        "target.write_text(\"print('after')\\n\", encoding='utf-8'); "
        "json.dump({"
        "'task_id': payload['task_id'], "
        "'mode': payload['mode'], "
        "'status': 'succeeded', "
        "'summary': 'external executor updated source file', "
        "'changed_files': ['src/app.py'], "
        "'tests_run': payload['contract']['tests'], "
        "'decisions': ['updated workspace source file'], "
        "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
        "'unresolved_risks': []"
        "}, sys.stdout)"
    )
    executor_command = f"{sys.executable} -c {json.dumps(script)}"

    create_exit_code = main(
        [
            "mission",
            "auto",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
            "--executor-command",
            executor_command,
            "--json",
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]
    task_id = created_payload["execution_reports"][0]["task_id"]

    patch_exit_code = main(
        [
            "mission",
            "patch",
            mission_id,
            task_id,
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
            "--json",
        ]
    )

    assert create_exit_code == 0
    assert patch_exit_code == 0
    patch_payload = json.loads(capsys.readouterr().out)
    assert patch_payload["task_id"] == task_id
    assert patch_payload["patch_empty"] is False
    assert patch_payload["patch_changed_files"] == ["src/app.py"]
    assert "-print('before')" in patch_payload["content"]
    assert "+print('after')" in patch_payload["content"]


def test_cli_workspace_command_reads_persisted_task_workspace(tmp_path, capsys) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "codemesh-state"

    create_exit_code = main(
        [
            "mission",
            "create",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
            "--json",
        ]
    )
    created_payload = json.loads(capsys.readouterr().out)
    mission_id = created_payload["mission"]["mission_snapshot"]["mission_id"]
    task_id = "manual-task"
    workspace_path = state_root / "workspaces" / mission_id / task_id
    workspace_path.mkdir(parents=True)
    (workspace_path / ".codemesh-workspace.json").write_text(
        json.dumps({"workspace_state": "active", "workspace_mode": "copy"}),
        encoding="utf-8",
    )

    workspace_exit_code = main(
        [
            "mission",
            "workspace",
            mission_id,
            task_id,
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
            "--json",
        ]
    )

    assert create_exit_code == 0
    assert workspace_exit_code == 0
    workspace_payload = json.loads(capsys.readouterr().out)
    assert workspace_payload["task_id"] == task_id
    assert workspace_payload["workspace_path"] == str(workspace_path.resolve())
    assert workspace_payload["recovery_action"] == "none"
    assert workspace_payload["retry_safe"] is False
    assert workspace_payload["cleanup_safe"] is False
    assert workspace_payload["metadata"]["workspace_state"] == "active"
    assert workspace_payload["metadata"]["workspace_mode"] == "copy"
    assert workspace_payload["metadata"]["recovery_action"] == "none"
    assert workspace_payload["metadata"]["openable"] is True
