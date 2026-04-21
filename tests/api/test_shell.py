from __future__ import annotations

import json
import shlex
from copy import deepcopy
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from codemesh.api.cli import _run_resume, _run_start, main
from codemesh.api.shell import InteractiveMissionShell
from codemesh.app import build_runtime
from codemesh.execution import StubExecutor
from codemesh.missions import MissionControlError, MissionNotFoundError


@pytest.fixture(autouse=True)
def _patch_cli_runtime_builder_for_shell_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    def _build_runtime_with_stub(
        *,
        project_root: str,
        state_root: str | None,
        executor_command: str | None = None,
        executor_protocol: str = "raw_request",
    ):
        resolved_project_root = Path(project_root).expanduser().resolve()
        resolved_state_root = (
            Path(state_root).expanduser().resolve()
            if state_root is not None
            else resolved_project_root / ".codemesh"
        )
        if executor_command is not None:
            return build_runtime(
                project_root=resolved_project_root,
                state_root=resolved_state_root,
                executor_command=tuple(shlex.split(executor_command)),
                executor_protocol=executor_protocol,
            )
        return build_runtime(
            project_root=resolved_project_root,
            state_root=resolved_state_root,
            executor=StubExecutor(),
        )

    monkeypatch.setattr("codemesh.api.cli._build_runtime", _build_runtime_with_stub)


class _ShellRecoveryService:
    def __init__(self) -> None:
        self._workspaces = {
            "T-3": self._workspace_payload(
                "T-3",
                lifecycle_status="retained",
                recovery_action="retry",
                recommended_action="retry_from_workspace",
                recovery_hint="workspace was retained after a blocked execution",
                retry_safe=True,
            ),
            "T-4": self._workspace_payload(
                "T-4",
                lifecycle_status="merged",
                recovery_action="cleanup",
                recommended_action="cleanup",
                recovery_hint="workspace changes were merged and can now be cleaned",
                cleanup_safe=True,
            ),
            "T-2": self._workspace_payload(
                "T-2",
                lifecycle_status="cleaned",
                recovery_action="none",
                recommended_action="inspect_workspaces",
                recovery_hint="workspace is already cleaned and cannot be retried",
                terminal=True,
            ),
        }

    def get_mission(self, mission_id: str) -> SimpleNamespace:
        del mission_id
        return SimpleNamespace(
            mission_snapshot=SimpleNamespace(
                phase=SimpleNamespace(value="executing"),
                status=SimpleNamespace(value="active"),
                current_gate=None,
            ),
            planning_modules=("execution",),
            acceptance_summary=SimpleNamespace(accepted=False),
        )

    def get_operations_summary(self, mission_id: str) -> SimpleNamespace:
        del mission_id
        return SimpleNamespace(
            total_count=4,
            trace_count=2,
            succeeded_count=2,
            failed_count=1,
            blocked_count=1,
        )

    def get_timeline(self, mission_id: str) -> list[SimpleNamespace]:
        del mission_id
        return [
            SimpleNamespace(
                event_id=1,
                event_type="mission:created",
                payload={"mission_id": "mission-001"},
            )
        ]

    def get_operations_diagnosis(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "severity": "critical",
            "recommended_surface": "operation_trace_tree",
            "reason": "latest blocked operation should be inspected through trace tree",
            "latest_failure_event": "execution.task.run",
            "latest_trace_id": "trace-1",
            "latest_task_id": "T-1",
        }

    def list_task_workspaces(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [deepcopy(workspace) for workspace in self._workspaces.values()]

    def get_task_workspace(self, mission_id: str, task_id: str) -> dict[str, object]:
        del mission_id
        if task_id not in self._workspaces:
            raise MissionNotFoundError(f"workspace {task_id!r} not found")
        return deepcopy(self._workspaces[task_id])

    def recover_task_workspace(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, object]:
        del mission_id
        workspace = self.get_task_workspace("mission-001", task_id)
        if action == "retry":
            if workspace.get("retry_safe") is not True:
                raise MissionControlError(
                    f"workspace {task_id!r} is not recoverable via retry"
                )
            self._workspaces[task_id] = self._workspace_payload(
                task_id,
                lifecycle_status="active",
                recovery_action="open",
                recommended_action="open_workspace",
                recovery_hint="workspace was reopened for retry",
                comments=comments,
                decided_by=decided_by,
            )
        elif action == "cleanup":
            if workspace.get("cleanup_safe") is not True:
                raise MissionControlError(
                    f"workspace {task_id!r} is not recoverable via cleanup"
                )
            self._workspaces[task_id] = self._workspace_payload(
                task_id,
                lifecycle_status="cleaned",
                recovery_action="none",
                recommended_action="inspect_workspaces",
                recovery_hint="workspace has been cleaned after review",
                terminal=True,
                comments=comments,
                decided_by=decided_by,
            )
        else:
            raise MissionControlError(
                "workspace recovery action must be one of: retry, cleanup"
            )
        return {"task_id": task_id, "result": "applied"}

    def get_task_interventions(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return []

    def get_upward_review_chain(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "artifact_type": "upward_review_chain",
            "overall_status": "blocked",
            "layers": [{"layer_id": "L4", "status": "blocked"}],
        }

    def get_module_delivery_bundles(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return []

    def get_runtime_health(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "severity": "warning",
            "summary": "runtime health=warning; pass=3, warn=1, fail=0",
            "checks": [
                {
                    "check_id": "state_file_present",
                    "status": "pass",
                    "severity": "healthy",
                    "detail": "state snapshot is present",
                },
                {
                    "check_id": "workspace_lifecycle_integrity",
                    "status": "warn",
                    "severity": "warning",
                    "detail": "workspace lifecycle requires manual resolution",
                    "recommendation": "inspect workspaces",
                },
            ],
            "primary_inspect_selector": "runtime-health",
            "suggested_inspect_selectors": ["runtime-health", "workspaces"],
            "suggested_queries": ["inspect runtime-health", "inspect workspaces"],
        }

    def get_runtime_layout(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "project_root": "/tmp/project",
            "state_root": "/tmp/project/.codemesh",
            "source_of_truth_keys": ["state_json"],
            "resume_read_order": ["state_json"],
            "primary_inspect_selector": "runtime-layout",
            "suggested_inspect_selectors": ["runtime-layout", "runtime-health"],
            "suggested_queries": ["inspect runtime-layout", "inspect runtime-health"],
            "entries": [
                {
                    "key": "state_json",
                    "path": "/tmp/project/.codemesh/missions/mission-001/state.json",
                    "category": "source_of_truth",
                    "required_for_resume": True,
                }
            ],
        }

    def record_task_intervention(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        guidance: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, object]:
        del mission_id
        return {
            "task_id": task_id,
            "action": action,
            "branch_task_id": "B-1" if action == "abort_branch" else None,
            "waived_task_ids": (task_id,),
            "blocked_task_ids": ("T-8",) if action == "abort_branch" else (),
            "guidance": guidance,
            "decided_by": decided_by,
            "ready_for_gate_b": False,
            "gate_b_opened": False,
            "intervention_count": 1,
            "current_phase": "executing",
            "current_gate": None,
        }

    @staticmethod
    def _workspace_payload(
        task_id: str,
        *,
        lifecycle_status: str,
        recovery_action: str,
        recommended_action: str,
        recovery_hint: str,
        retry_safe: bool = False,
        cleanup_safe: bool = False,
        terminal: bool = False,
        comments: str | None = None,
        decided_by: str | None = None,
    ) -> dict[str, object]:
        metadata: dict[str, object] = {
            "lifecycle_status": lifecycle_status,
            "recovery_action": recovery_action,
            "retry_safe": retry_safe,
            "cleanup_safe": cleanup_safe,
            "terminal": terminal,
        }
        if comments is not None:
            metadata["recovery_comments"] = comments
        if decided_by is not None:
            metadata["recovered_by"] = decided_by
        return {
            "task_id": task_id,
            "workspace_path": f"/tmp/mission-001/workspaces/{task_id}",
            "lifecycle_status": lifecycle_status,
            "recovery_action": recovery_action,
            "recommended_action": recommended_action,
            "recovery_hint": recovery_hint,
            "retry_safe": retry_safe,
            "cleanup_safe": cleanup_safe,
            "terminal": terminal,
            "metadata": metadata,
        }


@dataclass
class _ShellRecoveryRuntime:
    mission_control_service: _ShellRecoveryService
    project_root: Path = Path("/tmp/project")
    state_root: Path = Path("/tmp/project/.codemesh")


def _run_recovery_shell(*commands: str) -> str:
    output = StringIO()
    command_stream = iter(commands)
    shell = InteractiveMissionShell(
        runtime=_ShellRecoveryRuntime(mission_control_service=_ShellRecoveryService()),
        mission_id="mission-001",
        out=output,
        prompt_input=lambda _prompt: next(command_stream),
    )
    exit_code = shell.run()
    assert exit_code == 0
    return output.getvalue()


def test_interactive_start_shell_advances_to_gate_b_pending_after_gate_a_approval(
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
    assert "phase: gate_b_pending" in stdout.getvalue()
    assert "operations: total=" in stdout.getvalue()
    assert record.mission_snapshot.phase.value == "gate_b_pending"
    assert record.mission_snapshot.status.value == "active"
    assert record.mission_snapshot.current_gate is not None
    assert record.mission_snapshot.current_gate.value == "gate_b"


def test_interactive_shell_status_and_help_surface_workspace_recovery_actions() -> None:
    output = _run_recovery_shell("help", "quit")

    assert "workspace_recovery: T-3[retry],T-4[cleanup]" in output
    assert "recover-workspace <task_id> <retry|cleanup> [comments...]" in output
    assert "next_actions:" in output
    assert "next" in output
    assert "watch [limit|mode] [limit|mode]" in output


def test_interactive_shell_next_surfaces_ranked_actions_with_reason() -> None:
    output = _run_recovery_shell("next", "quit")

    assert "next_phase: executing" in output
    assert "next_gate: none" in output
    assert "1. inspect task_tree -" in output
    assert "inspect operations-diagnosis" in output
    assert "recover-workspace <task_id> <retry|cleanup>" in output


def test_interactive_shell_watch_accepts_custom_limit() -> None:
    output = _run_recovery_shell("watch 1", "quit")

    assert "timeline(mode=all,last=1)" in output
    assert "mission:created" in output


def test_interactive_shell_watch_rejects_invalid_limit() -> None:
    output = _run_recovery_shell("watch nope", "quit")

    assert "error: watch mode must be one of: all|failures" in output
    assert "hint: run 'next' for guided actions or 'help' for full commands" in output


def test_interactive_shell_watch_failures_mode_filters_timeline() -> None:
    output = _run_recovery_shell("watch failures", "quit")

    assert "timeline(mode=failures,last=0)" in output


def test_interactive_shell_inspect_operations_diagnosis_uses_direct_surface() -> None:
    output = _run_recovery_shell("inspect operations-diagnosis", "quit")

    assert '"severity": "critical"' in output
    assert '"recommended_surface": "operation_trace_tree"' in output
    assert '"latest_failure_event": "execution.task.run"' in output


def test_interactive_shell_inspect_task_interventions_is_supported() -> None:
    output = _run_recovery_shell("inspect task-interventions", "quit")

    assert "[]" in output


def test_interactive_shell_inspect_runtime_health_is_supported() -> None:
    output = _run_recovery_shell("inspect runtime-health", "quit")

    assert '"severity": "warning"' in output
    assert '"primary_inspect_selector": "runtime-health"' in output


def test_interactive_shell_inspect_runtime_layout_is_supported() -> None:
    output = _run_recovery_shell("inspect runtime-layout", "quit")

    assert '"source_of_truth_keys"' in output
    assert '"primary_inspect_selector": "runtime-layout"' in output


def test_interactive_shell_inspect_targets_lists_supported_selectors() -> None:
    output = _run_recovery_shell("inspect targets", "quit")

    assert '"selectors"' in output
    assert '"module-delivery-bundles"' in output
    assert '"operations-diagnosis"' in output
    assert '"runtime-health"' in output
    assert '"runtime-layout"' in output
    assert '"gate-markdown-audit"' in output
    assert '"operation-trace <trace_id>"' in output


def test_interactive_shell_unknown_command_suggests_closest_match() -> None:
    output = _run_recovery_shell("statsu", "quit")

    assert "did you mean 'status'" in output


def test_interactive_shell_unknown_inspect_selector_suggests_closest_match() -> None:
    output = _run_recovery_shell("inspect opertions", "quit")

    assert "did you mean 'operations'" in output
    assert "inspect targets" in output


def test_interactive_shell_recover_workspace_outputs_canonical_fields() -> None:
    output = _run_recovery_shell(
        "recover-workspace T-3 retry retry after fixing scope drift",
        "quit",
    )

    assert '"task_id": "T-3"' in output
    assert '"lifecycle_status": "active"' in output
    assert '"recommended_action": "open_workspace"' in output
    assert '"recovery_hint": "workspace was reopened for retry"' in output
    assert '"recovery_comments": "retry after fixing scope drift"' in output


def test_interactive_shell_recover_workspace_reports_invalid_action() -> None:
    output = _run_recovery_shell("recover-workspace T-3 rebuild", "quit")

    assert "error: recover-workspace action must be one of: retry|cleanup" in output


def test_interactive_shell_recover_workspace_reports_unrecoverable_state() -> None:
    output = _run_recovery_shell("recover-workspace T-2 retry", "quit")

    assert "error: workspace 'T-2' is not recoverable via retry" in output


def test_interactive_shell_recover_workspace_reports_missing_task() -> None:
    output = _run_recovery_shell("recover-workspace T-99 cleanup", "quit")

    assert "error: workspace 'T-99' not found" in output


def test_interactive_shell_intervene_skip_outputs_structured_payload() -> None:
    output = _run_recovery_shell("intervene T-4 skip skip for now", "quit")

    assert '"task_id": "T-4"' in output
    assert '"action": "skip"' in output
    assert '"result": "task_skipped"' in output
    assert '"lifecycle_status": "cleaned"' in output
    assert '"recovery_comments": "skip for now"' in output
    assert '"intervention"' in output
    assert '"waived_task_ids": [' in output


def test_interactive_shell_intervene_rejects_invalid_action() -> None:
    output = _run_recovery_shell("intervene T-4 pause", "quit")

    assert "error: intervene action must be one of:" in output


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
        [
            "inspect gate_packet",
            "inspect brief",
            "approve",
            "approve",
            "inspect repository_qa",
            "quit",
        ]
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
    assert '"summary": "repository checks passed (' in output
    assert '"name": "python_file_line_limit"' in output


def test_interactive_resume_shell_can_inspect_gate_markdown_audit(tmp_path, capsys) -> None:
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
    commands = iter(["inspect gate-markdown-audit", "quit"])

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
    assert "# Gate A Review -" in output
    assert "#### Role System Prompt" in output
    assert "You are the Product Strategist." in output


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


def test_interactive_resume_shell_can_inspect_operations_diagnosis(tmp_path, capsys) -> None:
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
    commands = iter(["inspect operations_diagnosis", "quit"])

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
    assert '"recommended_surface"' in output
    assert '"reason"' in output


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
