from __future__ import annotations

import json
import sys
from copy import deepcopy
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from codemesh.api.cli import (
    _resolve_executor_command,
    _resolve_runtime_roots,
    _run_drive,
    main,
)
from codemesh.app import build_runtime
from codemesh.execution import StubExecutor
from codemesh.missions import MissionControlError, MissionNotFoundError


@pytest.fixture(autouse=True)
def _patch_cli_runtime_builder_for_isolated_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    def _build_runtime_with_stub(
        *,
        project_root: str,
        state_root: str | None,
        executor_command: str | None = None,
        executor_protocol: str = "raw_request",
    ):
        resolved_project_root, resolved_state_root = _resolve_runtime_roots(
            project_root=project_root,
            state_root=state_root,
        )
        if executor_command is not None:
            return build_runtime(
                project_root=resolved_project_root,
                state_root=resolved_state_root,
                executor_command=tuple(_resolve_executor_command(executor_command) or ()),
                executor_protocol=executor_protocol,
            )
        return build_runtime(
            project_root=resolved_project_root,
            state_root=resolved_state_root,
            executor=StubExecutor(),
        )

    monkeypatch.setattr("codemesh.api.cli._build_runtime", _build_runtime_with_stub)


class _RecoveryService:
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

    def get_mission(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_snapshot": {
                "mission_id": "mission-001",
                "phase": "executing",
                "status": "active",
                "current_gate": None,
            }
        }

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
            "version": 1,
            "overall_status": "blocked",
            "overall_summary": "upward review chain is blocked on module send-back evidence",
            "blocking_layer_ids": ["L4", "L3", "L2"],
            "layers": [
                {
                    "layer_id": "L4",
                    "role": "Planning/Contract Layer",
                    "review_kind": "verification",
                    "status": "blocked",
                    "summary": "planning verification is blocked",
                    "evidence": ["module delivery bundles reviewed: 1 (pass=0, fail=0, blocked=1)"],
                    "guidance": ["rerun the affected module bundle"],
                    "artifact_refs": ["mission-001:module_delivery_bundle:B-1"],
                }
            ],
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
            "checks": [],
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
            "blocked_task_ids": ("T-9",) if action == "abort_branch" else (),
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


class _RecoveryRuntime:
    def __init__(self) -> None:
        self.mission_control_service = _RecoveryService()
        self.project_root = Path("/tmp/project")
        self.state_root = Path("/tmp/project/.codemesh")


class _PlanTemplateCaptureService:
    def __init__(self) -> None:
        self.last_create_call: dict[str, object] | None = None

    def create_mission(
        self,
        requirement: str,
        *,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        plan_template: str | None = None,
    ) -> dict[str, object]:
        self.last_create_call = {
            "requirement": requirement,
            "module": module,
            "modules": modules,
            "plan_template": plan_template,
        }
        return SimpleNamespace(mission_snapshot=SimpleNamespace(mission_id="mission-pt-001"))


class _PlanTemplateRuntime:
    def __init__(self, service: _PlanTemplateCaptureService) -> None:
        self.mission_control_service = service


def test_cli_auto_command_surfaces_completed_payload_for_default_happy_path(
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
    assert payload["mission"]["mission_snapshot"]["phase"] == "completed"
    assert payload["mission"]["mission_snapshot"]["status"] == "completed"
    assert payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert payload["acceptance"]["accepted"] is True
    assert payload["governance"]["proposals"] == []
    assert all(
        report["status"] == "pass" for report in payload["branch_acceptance_reports"]
    )
    mission_id = payload["mission"]["mission_snapshot"]["mission_id"]
    task_id = payload["execution_reports"][0]["task_id"]
    expected_patch_path = (
        Path(state_root) / "patches" / mission_id / f"{task_id}.patch"
    ).resolve()
    assert payload["execution_reports"][0]["patch_path"] == str(
        expected_patch_path
    )
    assert payload["execution_reports"][0]["patch_empty"] is False
    assert payload["execution_reports"][0]["patch_changed_files"]


def test_cli_start_command_parses_and_forwards_plan_template(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    service = _PlanTemplateCaptureService()
    runtime = _PlanTemplateRuntime(service)

    class _FakeShell:
        def __init__(self, **_: object) -> None:
            pass

        def run(self) -> int:
            return 0

    monkeypatch.setattr("codemesh.api.cli._build_runtime", lambda **_kwargs: runtime)
    monkeypatch.setattr("codemesh.api.cli.InteractiveMissionShell", _FakeShell)

    exit_code = main(
        [
            "start",
            "Build a user service",
            "--plan-template",
            "cli_tool",
            "--project-root",
            str(tmp_path / "project"),
            "--state-root",
            str(tmp_path / "state"),
        ]
    )

    assert exit_code == 0
    assert service.last_create_call == {
        "requirement": "Build a user service",
        "module": None,
        "modules": None,
        "plan_template": "cli_tool",
    }


def test_cli_workspace_recover_command_returns_canonical_workspace_payload(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    exit_code = main(
        [
            "mission",
            "workspace-recover",
            "mission-001",
            "T-3",
            "retry",
            "--comments",
            "retry after fixing scope drift",
            "--decided-by",
            "shell-user",
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["task_id"] == "T-3"
    assert payload["lifecycle_status"] == "active"
    assert payload["recommended_action"] == "open_workspace"
    assert payload["recovery_hint"] == "workspace was reopened for retry"
    assert payload["metadata"]["recovery_comments"] == "retry after fixing scope drift"
    assert payload["metadata"]["recovered_by"] == "shell-user"


def test_cli_workspace_recover_command_reports_unrecoverable_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    with pytest.raises(SystemExit, match="workspace 'T-2' is not recoverable via retry"):
        main(
            [
                "mission",
                "workspace-recover",
                "mission-001",
                "T-2",
                "retry",
                "--json",
            ]
        )


def test_cli_workspace_recover_command_reports_missing_workspace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    with pytest.raises(SystemExit, match="workspace 'T-99' not found"):
        main(
            [
                "mission",
                "workspace-recover",
                "mission-001",
                "T-99",
                "cleanup",
                "--json",
            ]
        )


def test_cli_workspace_recover_command_rejects_invalid_action() -> None:
    with pytest.raises(SystemExit):
        main(
            [
                "mission",
                "workspace-recover",
                "mission-001",
                "T-3",
                "rebuild",
                "--json",
            ]
        )


def test_cli_doctor_command_reads_runtime_health_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    exit_code = main(
        [
            "mission",
            "doctor",
            "mission-001",
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mission_id"] == "mission-001"
    assert payload["severity"] == "warning"
    assert payload["primary_inspect_selector"] == "runtime-health"


def test_cli_doctor_command_can_fail_on_critical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _CriticalService:
        def get_runtime_health(self, mission_id: str) -> dict[str, object]:
            return {
                "mission_id": mission_id,
                "severity": "critical",
                "summary": "runtime health=critical; pass=0, warn=0, fail=1",
                "checks": [],
            }

        def get_runtime_layout(self, mission_id: str) -> dict[str, object]:
            return {
                "mission_id": mission_id,
                "source_of_truth_keys": ["state_json"],
            }

    class _CriticalRuntime:
        mission_control_service = _CriticalService()
        project_root = Path("/tmp/project")
        state_root = Path("/tmp/project/.codemesh")

    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: _CriticalRuntime(),
    )

    exit_code = main(
        [
            "mission",
            "doctor",
            "mission-critical",
            "--fail-on-critical",
            "--json",
        ]
    )

    assert exit_code == 1


def test_cli_doctor_text_output_includes_truth_source(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    exit_code = main(
        [
            "mission",
            "doctor",
            "mission-001",
        ]
    )

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "severity=warning" in output
    assert "truth=state_json" in output


def test_cli_intervene_skip_command_returns_structured_payload(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    exit_code = main(
        [
            "mission",
            "intervene",
            "mission-001",
            "T-4",
            "skip",
            "--guidance",
            "skip for now",
            "--decided-by",
            "shell-user",
            "--json",
        ]
    )

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["task_id"] == "T-4"
    assert payload["action"] == "skip"
    assert payload["result"] == "task_skipped"
    assert payload["workspace"]["lifecycle_status"] == "cleaned"
    assert payload["workspace"]["metadata"]["recovery_comments"] == "skip for now"
    assert payload["workspace"]["metadata"]["recovered_by"] == "shell-user"
    assert payload["intervention"]["action"] == "skip"
    assert payload["intervention"]["waived_task_ids"] == ["T-4"]


def test_cli_intervene_manual_fix_requires_patch_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _RecoveryRuntime()
    monkeypatch.setattr(
        "codemesh.api.cli._build_runtime",
        lambda **_kwargs: runtime,
    )

    with pytest.raises(SystemExit, match="manual_fix requires non-empty patch_content"):
        main(
            [
                "mission",
                "intervene",
                "mission-001",
                "T-4",
                "manual_fix",
                "--json",
            ]
        )


def test_cli_drive_command_completes_when_gate_a_and_gate_b_are_approved(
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
    assert payload["mission"]["mission_snapshot"]["phase"] == "completed"
    assert payload["mission"]["mission_snapshot"]["status"] == "completed"
    assert payload["mission"]["mission_snapshot"]["current_gate"] is None
    assert payload["acceptance"]["accepted"] is True
    assert payload["governance"]["proposals"] == []
    assert len(payload["branch_acceptance_reports"]) == len(payload["option_memo"]["modules"])


def test_cli_drive_command_prompts_through_gate_b_and_finishes_happy_path(
    tmp_path,
) -> None:
    stdout = StringIO()
    responses = iter(["approve", "approve"])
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
    assert payload["mission"]["mission_snapshot"]["status"] == "completed"
    assert payload["mission"]["mission_snapshot"]["phase"] == "completed"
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
    assert gate_a_payload["mission"]["mission_snapshot"]["current_gate"] == "gate_b"
    assert gate_a_payload["mission"]["mission_snapshot"]["phase"] == "gate_b_pending"
    gate_b_exit_code = main(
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
    gate_b_payload = json.loads(capsys.readouterr().out)
    assert gate_b_exit_code == 0
    assert gate_b_payload["mission"]["mission_snapshot"]["phase"] == "completed"
    assert gate_b_payload["mission"]["mission_snapshot"]["status"] == "completed"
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
    gate_b_exit_code = main(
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
    gate_b_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_a_exit_code == 0
    assert gate_b_exit_code == 0
    assert created_payload["mission"]["planning_modules"] == ["qa"]
    assert gate_a_payload["mission"]["planning_modules"] == ["qa"]
    assert [contract["module"] for contract in gate_b_payload["task_contracts"]] == [
        "qa",
        "qa",
        "qa",
    ]
    assert len(gate_b_payload["branch_acceptance_reports"]) == 1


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
    gate_b_exit_code = main(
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
    gate_b_payload = json.loads(capsys.readouterr().out)

    assert create_exit_code == 0
    assert gate_a_exit_code == 0
    assert gate_b_exit_code == 0
    assert created_payload["mission"]["planning_modules"] == ["app", "api"]
    assert gate_a_payload["mission"]["planning_modules"] == ["app", "api"]
    assert [contract["module"] for contract in gate_b_payload["task_contracts"]] == [
        "app",
        "app",
        "app",
        "api",
        "api",
        "api",
    ]
    assert len(gate_b_payload["branch_acceptance_reports"]) == 2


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
    assert packet_payload["review_package"]["product_document"]["artifact_type"] == (
        "product_document"
    )
    assert packet_payload["review_package"]["brief"]["goal"] == "Build a user service"
    assert packet_payload["artifact_refs"]["mission_brief_id"].startswith("mission_brief:")


def test_cli_gate_package_command_reads_audit_markdown_view(tmp_path, capsys) -> None:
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
            "--markdown-view",
            "audit",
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
    assert packet_payload["view"] == "audit"
    assert "## Strategic Owner" in packet_payload["markdown"]
    assert "```text" in packet_payload["markdown"]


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


def test_cli_inspect_command_reads_gate_markdown_audit(tmp_path, capsys) -> None:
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
            "gate-markdown-audit",
            "--project-root",
            str(project_root),
            "--state-root",
            state_root,
        ]
    )
    inspect_output = capsys.readouterr().out

    assert create_exit_code == 0
    assert inspect_exit_code == 0
    assert inspect_output.startswith("# Gate A Review - ")
    assert "#### Role System Prompt" in inspect_output
    assert "You are the Product Strategist." in inspect_output


def test_cli_inspect_command_reads_organization_blueprint_payload(tmp_path, capsys) -> None:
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
            "organization-blueprint",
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
    assert inspect_payload["artifact_type"] == "organization_blueprint"
    assert inspect_payload["identity"] == "CodeMesh Builder"
    assert inspect_payload["layers"][0]["layer_id"] == "H0"


def test_cli_inspect_command_reads_product_document_payload(tmp_path, capsys) -> None:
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
            "product-document",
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
    assert inspect_payload["artifact_type"] == "product_document"
    assert inspect_payload["goal"] == "Build a user service"
    assert inspect_payload["recommended_option"]


def test_cli_inspect_command_reads_architecture_document_payload(tmp_path, capsys) -> None:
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

    approve_exit_code = main(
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
    assert approve_exit_code == 0
    capsys.readouterr()

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "architecture-document",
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
    assert inspect_payload["artifact_type"] == "architecture_document"
    assert inspect_payload["goal"] == "Build a user service"
    assert inspect_payload["product_document_ref"] == f"product_document:{mission_id}"
    assert inspect_payload["module_responsibilities"]


def test_cli_inspect_command_reads_task_interventions_payload(tmp_path, capsys) -> None:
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
            "task-interventions",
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
    assert inspect_payload == []


def test_cli_inspect_command_reads_module_delivery_bundle_payloads(tmp_path, capsys) -> None:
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

    approve_gate_a_exit_code = main(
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
    assert approve_gate_a_exit_code == 0
    capsys.readouterr()

    approve_gate_b_exit_code = main(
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
    assert approve_gate_b_exit_code == 0
    capsys.readouterr()

    inspect_exit_code = main(
        [
            "mission",
            "inspect",
            mission_id,
            "module-delivery-bundles",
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
    assert inspect_payload
    assert inspect_payload[0]["artifact_type"] == "module_delivery_bundle"
    assert inspect_payload[0]["branch_task_id"]


def test_cli_inspect_command_reads_upward_review_chain_payload(tmp_path, capsys) -> None:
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
            "upward-review-chain",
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
    assert inspect_payload["artifact_type"] == "upward_review_chain"
    assert inspect_payload["overall_status"] == "blocked"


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


def test_cli_inspect_command_reads_operations_diagnosis_payloads(tmp_path, capsys) -> None:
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
            "operations-diagnosis",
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
    assert inspect_payload["recommended_surface"] in {
        "timeline",
        "operation_trace_tree",
        "repository_qa_report",
        "execution_reports",
        "governance",
    }
    assert "reason" in inspect_payload


def test_cli_inspect_command_reads_runtime_health_payloads(tmp_path, capsys) -> None:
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
            "runtime-health",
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
    assert inspect_payload["mission_id"] == mission_id
    assert inspect_payload["primary_inspect_selector"] == "runtime-health"
    assert "checks" in inspect_payload
    assert inspect_payload["severity"] in {"healthy", "warning", "critical"}


def test_cli_inspect_command_reads_runtime_layout_payloads(tmp_path, capsys) -> None:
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
            "runtime-layout",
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
    assert inspect_payload["mission_id"] == mission_id
    assert inspect_payload["primary_inspect_selector"] == "runtime-layout"
    assert "entries" in inspect_payload
    assert "source_of_truth_keys" in inspect_payload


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
    source_dir = project_root / "src" / "codemesh" / "app"
    source_dir.mkdir(parents=True)
    (source_dir / "__init__.py").write_text("VALUE = 'before'\n", encoding="utf-8")
    state_root = tmp_path / "codemesh-state"
    script = (
        "import json, pathlib, sys; "
        "payload = json.load(sys.stdin); "
        "target = ("
        "pathlib.Path(payload['codebase_root']) "
        "/ 'src' / 'codemesh' / 'app' / '__init__.py'"
        "); "
        "target.write_text(\"VALUE = 'after'\\n\", encoding='utf-8'); "
        "json.dump({"
        "'task_id': payload['task_id'], "
        "'mode': payload['mode'], "
        "'status': 'succeeded', "
        "'summary': 'external executor updated scoped source file', "
        "'changed_files': ['src/codemesh/app/__init__.py'], "
        "'tests_run': payload['contract']['tests'], "
        "'decisions': ['updated workspace scoped source file'], "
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
    assert patch_payload["patch_changed_files"] == ["src/codemesh/app/__init__.py"]
    assert "-VALUE = 'before'" in patch_payload["content"]
    assert "+VALUE = 'after'" in patch_payload["content"]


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
