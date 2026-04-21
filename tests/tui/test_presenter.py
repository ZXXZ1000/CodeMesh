from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from codemesh.app import build_runtime
from codemesh.execution import StubExecutor
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionControlError, MissionNotFoundError
from codemesh.missions.events import MissionEventStore
from codemesh.tui import CodeMeshTuiPresenter


class _TuiWorkspaceService:
    def __init__(
        self,
        *,
        phase: str = "executing",
        status: str = "active",
        current_gate: GateName | None = None,
        recommended_surface: str = "operation_trace_tree",
        latest_trace_id: str | None = "trace-1",
    ) -> None:
        self.phase = phase
        self.status = status
        self.current_gate = current_gate
        self.recommended_surface = recommended_surface
        self.latest_trace_id = latest_trace_id
        self._event_store = MissionEventStore()
        self._proposals = [
            {
                "proposal_id": "P-1",
                "status": "pending",
                "title": "Promote repository policy",
            }
        ]
        self._repository_qa = {
            "summary": "Repository QA found a blocking check",
            "status": "fail",
            "scope": ["src/codemesh/tui"],
        }
        self._operation_traces = [
            {
                "trace_id": "trace-1",
                "status": "blocked",
                "task_id": "T-3",
                "event": "execution.task.run",
            }
        ]
        self._trace_trees = {
            "trace-1": {
                "trace_id": "trace-1",
                "root_span_id": "span-1",
                "children": [{"span_id": "span-2", "status": "blocked"}],
            }
        }
        self._task_interventions: list[dict[str, object]] = []
        self._workspaces = {
            "T-3": self._workspace_payload(
                "T-3",
                lifecycle_status="retained",
                recovery_action="retry",
                recommended_action="retry_from_workspace",
                recovery_hint="workspace was retained after a blocked execution",
                retry_safe=True,
                openable=True,
            ),
            "T-4": self._workspace_payload(
                "T-4",
                lifecycle_status="merged",
                recovery_action="cleanup",
                recommended_action="cleanup",
                recovery_hint="workspace changes were merged and can now be cleaned",
                cleanup_safe=True,
                openable=True,
            ),
            "T-2": self._workspace_payload(
                "T-2",
                lifecycle_status="cleaned",
                recovery_action="none",
                recommended_action="inspect_workspaces",
                recovery_hint="workspace is already cleaned and cannot be retried",
                terminal=True,
                openable=False,
            ),
        }
        self._event_store.append(
            mission_id="mission-001",
            event_type="mission:created",
            payload={"mission_id": "mission-001"},
        )

    def get_mission(self, mission_id: str) -> SimpleNamespace:
        del mission_id
        return SimpleNamespace(
            mission_snapshot=SimpleNamespace(
                phase=SimpleNamespace(value=self.phase),
                status=SimpleNamespace(value=self.status),
                current_gate=self.current_gate,
            ),
            raw_request="Upgrade the mission control desk",
            planning_modules=("tui",),
            acceptance_summary=SimpleNamespace(accepted=False),
        )

    def get_stage_statuses(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "stages": (
                {
                    "stage": "S1",
                    "name": "Product Convergence",
                    "status": "completed",
                    "main_artifact_id": "art-product",
                    "approval_id": None,
                    "blocked_by": None,
                },
                {
                    "stage": "S2",
                    "name": "Architecture Convergence",
                    "status": "completed",
                    "main_artifact_id": "art-architecture",
                    "approval_id": None,
                    "blocked_by": None,
                },
                {
                    "stage": "S3",
                    "name": "Task Decomposition",
                    "status": "completed",
                    "main_artifact_id": "art-goal",
                    "approval_id": None,
                    "blocked_by": None,
                },
                {
                    "stage": "S4",
                    "name": "Execution & Verification",
                    "status": "running" if self.phase == "executing" else "waiting_human_approval",
                    "main_artifact_id": "art-task-tree",
                    "approval_id": "apv-001" if self.current_gate is not None else None,
                    "blocked_by": None,
                },
                {
                    "stage": "S5",
                    "name": "Strategic Acceptance",
                    "status": "not_started",
                    "main_artifact_id": None,
                    "approval_id": None,
                    "blocked_by": None,
                },
            ),
        }

    def list_artifact_library(
        self,
        mission_id: str,
        *,
        artifact_type: str | None = None,
    ) -> dict[str, object]:
        del mission_id, artifact_type
        return {
            "mission_id": "mission-001",
            "items": (
                {
                    "artifact_id": "art-task-tree",
                    "artifact_type": "task_tree",
                    "title": "Task Tree",
                    "status": "current",
                    "stage": "S4",
                },
                {
                    "artifact_id": "art-goal",
                    "artifact_type": "goal_brief",
                    "title": "Goal Brief",
                    "status": "current",
                    "stage": "S3",
                },
            ),
        }

    def get_artifact_versions(self, artifact_id: str) -> dict[str, object]:
        del artifact_id
        return {
            "versions": (
                {"lineage_version": 1, "status": "superseded"},
                {"lineage_version": 2, "status": "current"},
            )
        }

    def get_execution_summary(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "status": "running",
            "summary": "execution is active with one blocked task",
            "total_tasks": 3,
            "completed": 1,
            "running": 1,
            "blocked": 1,
            "failed": 0,
            "not_started": 1,
            "current_tasks": (
                {
                    "task_id": "T-3",
                    "title": "Inspect retained workspace",
                    "module": "execution",
                    "status": "blocked",
                },
            ),
        }

    def get_integrity_summary(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "status": "warning",
            "configured_executor_kind": "codex",
            "summary": "workspace lifecycle still needs attention",
            "issues": ("workspace lifecycle still needs attention",),
        }

    def get_reviews_summary(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "status": "blocked",
            "final_decision": "rework_required",
            "items": (
                {
                    "review_id": "rev-1",
                    "title": "Repository QA",
                    "summary": "repository QA found a blocking check",
                    "status": "blocked",
                },
            ),
        }

    def get_gate_packet(self, mission_id: str, gate_name: GateName) -> SimpleNamespace:
        del mission_id, gate_name
        return SimpleNamespace(summary="Gate review is waiting", allowed_actions=())

    def get_task_tree(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "nodes": [
                {
                    "task_id": "B-1",
                    "name": "workspace branch",
                    "node_type": "branch",
                    "children": ["T-1", "T-3"],
                    "branch_acceptance": {"scope": ["src/codemesh/tui/"]},
                },
                {
                    "task_id": "T-1",
                    "name": "Investigate recovery path",
                    "node_type": "leaf",
                },
                {
                    "task_id": "T-3",
                    "name": "Inspect retained workspace",
                    "node_type": "leaf",
                    "depends_on": ["T-1"],
                },
            ]
        }

    def get_task_contracts(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [
            {
                "task_id": "T-1",
                "filesystem_scope": {"owned_paths": ["src/codemesh/tui/"]},
            },
            {
                "task_id": "T-3",
                "filesystem_scope": {"owned_paths": ["src/codemesh/execution/"]},
            },
        ]

    def get_execution_reports(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [
            {"task_id": "T-1", "status": "succeeded"},
            {"task_id": "T-3", "status": "failed"},
        ]

    def get_branch_acceptance_reports(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [{"branch_task_id": "B-1", "status": "pass"}]

    def get_timeline(self, mission_id: str) -> list[SimpleNamespace]:
        del mission_id
        return list(self._event_store.list_events("mission-001"))

    def subscribe_events(self, mission_id: str):
        del mission_id
        return self._event_store.subscribe("mission-001")

    def get_operations_summary(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "total_count": 4,
            "trace_count": 1,
            "succeeded_count": 2,
            "failed_count": 1,
            "blocked_count": 1,
            "diagnosis": self.get_operations_diagnosis("mission-001"),
        }

    def get_operations_diagnosis(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "severity": "critical",
            "recommended_surface": self.recommended_surface,
            "reason": "latest blocked operation should be inspected through trace tree",
            "latest_failure_event": "execution.task.run",
            "latest_trace_id": self.latest_trace_id,
            "latest_task_id": "T-3",
            "primary_inspect_selector": "operations-traces",
            "suggested_inspect_selectors": [
                "operations-traces",
                "operation-trace",
                "repository-qa",
            ],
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
                openable=True,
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
                openable=False,
            )
        else:
            raise MissionControlError(
                "workspace recovery action must be one of: retry, cleanup"
            )
        return {"task_id": task_id, "result": "applied"}

    def get_proposals(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return deepcopy(self._proposals)

    def get_repository_qa_report(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return deepcopy(self._repository_qa)

    def get_task_interventions(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return deepcopy(self._task_interventions)

    def get_upward_review_chain(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "artifact_type": "upward_review_chain",
            "overall_status": "blocked",
            "layers": [{"layer_id": "L4", "status": "blocked"}],
        }

    def get_module_delivery_bundles(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return [
            {
                "artifact_type": "module_delivery_bundle",
                "version": 1,
                "module": "app",
                "branch_task_id": "B-1",
                "status": "pass",
                "summary": "module app integrated cleanly",
                "child_deliveries": [],
            }
        ]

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
        payload = {
            "task_id": task_id,
            "action": action,
            "branch_task_id": "B-1" if action == "abort_branch" else None,
            "waived_task_ids": (task_id,),
            "blocked_task_ids": ("T-8",) if action == "abort_branch" else (),
            "guidance": guidance,
            "decided_by": decided_by,
            "ready_for_gate_b": False,
            "gate_b_opened": False,
            "intervention_count": len(self._task_interventions) + 1,
            "current_phase": "executing",
            "current_gate": None,
        }
        self._task_interventions.append(payload)
        return deepcopy(payload)

    def get_runtime_health(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "mission_id": "mission-001",
            "severity": "warning",
            "summary": "runtime health=warning; pass=4, warn=1, fail=0",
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

    def get_goal_brief(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "commander_intent": "Keep the mission desk explicit, reviewable, and auditable.",
            "success_criteria": [
                "Current stage is obvious",
                "Evidence is visible",
                "Blocked work is immediately obvious",
            ],
            "non_goals": [
                "Do not hide approval state",
            ],
        }

    def get_product_document(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "artifact_type": "product_document",
            "target_user": "operator",
            "recommended_option": "mission-control-desk",
        }

    def get_architecture_document(self, mission_id: str) -> dict[str, object]:
        del mission_id
        return {
            "artifact_type": "architecture_document",
            "responsibilities": ["tui", "api", "observability"],
        }

    def get_operation_traces(self, mission_id: str) -> list[dict[str, object]]:
        del mission_id
        return deepcopy(self._operation_traces)

    def get_operation_trace_tree(self, mission_id: str, trace_id: str) -> dict[str, object]:
        del mission_id
        if trace_id not in self._trace_trees:
            raise MissionNotFoundError(f"trace {trace_id!r} not found")
        return deepcopy(self._trace_trees[trace_id])

    def get_brainstorm_markdown(self, mission_id: str) -> str:
        del mission_id
        return (
            "# Brainstorm Review\n\n"
            "## Product Strategist\n"
            "- Start from bounded contracts and explicit acceptance.\n\n"
            "## UX-Flow Designer\n"
            "- Leave room for future adapters without widening the first slice."
        )

    def get_gate_markdown(self, mission_id: str, gate_name: GateName) -> str:
        del mission_id
        return (
            "# Gate Review\n\n"
            f"Current gate: {gate_name.value}\n\n"
            "## Approval focus\n"
            "- Check whether the human-readable evidence is sufficient."
        )

    def get_gate_markdown_audit(self, mission_id: str, gate_name: GateName) -> str:
        del mission_id
        return (
            "# Gate Review Audit\n\n"
            f"Current gate: {gate_name.value}\n\n"
            "## Role Prompt\n"
            "Strategic Owner keeps the goal boundary explicit."
        )

    def emit_live_event(
        self,
        *,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        self._event_store.append(
            mission_id="mission-001",
            event_type=event_type,
            payload=payload,
        )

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
        openable: bool = True,
    ) -> dict[str, object]:
        metadata: dict[str, object] = {
            "lifecycle_status": lifecycle_status,
            "recovery_action": recovery_action,
            "retry_safe": retry_safe,
            "cleanup_safe": cleanup_safe,
            "terminal": terminal,
            "openable": openable,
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
            "openable": openable,
            "metadata": metadata,
        }


@dataclass
class _TuiRuntime:
    mission_control_service: _TuiWorkspaceService
    project_root: Path = Path("/tmp/project")
    state_root: Path = Path("/tmp/project/.codemesh")


def _build_workspace_presenter(
    *,
    phase: str = "executing",
    current_gate: GateName | None = None,
    recommended_surface: str = "operation_trace_tree",
    latest_trace_id: str | None = "trace-1",
) -> CodeMeshTuiPresenter:
    service = _TuiWorkspaceService(
        phase=phase,
        current_gate=current_gate,
        recommended_surface=recommended_surface,
        latest_trace_id=latest_trace_id,
    )
    return CodeMeshTuiPresenter(
        runtime=_TuiRuntime(mission_control_service=service),
        mission_id="mission-001",
    )


def test_tui_presenter_supports_status_inspect_and_approve_flow(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(
        project_root=str(project_root),
        state_root=str(state_root),
        executor=StubExecutor(),
    )
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    initial_view = presenter.build_view()
    brief_result = presenter.run_command("inspect brief")
    gate_a_result = presenter.run_command("approve")
    status_result = presenter.run_command("status")

    assert initial_view.phase == "gate_a_pending"
    assert initial_view.main_title == "Product Document"
    assert initial_view.dashboard.current_stage_title.startswith("S1")
    assert initial_view.dashboard.artifact_title == "Product Document"
    assert '"artifact_type": "mission_brief"' in brief_result.output
    assert brief_result.view.main_title == "Mission Brief"
    assert gate_a_result.view.phase != "gate_a_pending"
    assert gate_a_result.view.status in {"active", "completed"}
    assert "phase:" in status_result.output
    assert "Status" in status_result.view.sidebar_text


def test_tui_presenter_can_focus_product_document(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(
        project_root=str(project_root),
        state_root=str(state_root),
        executor=StubExecutor(),
    )
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("inspect product-document")

    assert result.view.main_title == "Product Document"
    assert '"artifact_type": "product_document"' in result.output
    assert '"recommended_option"' in result.output


def test_tui_presenter_can_focus_organization_blueprint(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(
        project_root=str(project_root),
        state_root=str(state_root),
        executor=StubExecutor(),
    )
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("inspect organization-blueprint")

    assert result.view.main_title == "Organization Blueprint"
    assert '"artifact_type": "organization_blueprint"' in result.output
    assert '"layer_id": "H0"' in result.output


def test_tui_presenter_can_focus_architecture_document(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(
        project_root=str(project_root),
        state_root=str(state_root),
        executor=StubExecutor(),
    )
    record = runtime.mission_control_service.create_mission("Build a user service")
    mission_id = record.mission_snapshot.mission_id
    runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    presenter = CodeMeshTuiPresenter(runtime=runtime, mission_id=mission_id)

    result = presenter.run_command("inspect architecture-document")

    assert result.view.main_title == "Architecture Document"
    assert '"artifact_type": "architecture_document"' in result.output
    assert f'"product_document_ref": "product_document:{mission_id}"' in result.output


def test_tui_presenter_watch_switches_main_panel_to_timeline_mode(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("watch")

    assert result.output == "timeline watch mode enabled (mode=all, last=40)"
    assert result.view.main_title == "Timeline Watch"
    assert "mission:created" in result.view.main_text


def test_tui_presenter_watch_accepts_custom_limit(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_and_run("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("watch 1")

    assert result.output == "timeline watch mode enabled (mode=all, last=1)"
    assert result.view.main_title == "Timeline Watch"
    assert len(result.view.main_text.splitlines()) == 1


def test_tui_presenter_watch_rejects_invalid_limit() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("watch nope")

    assert "error: watch mode must be one of: all|failures" in result.output
    assert "hint: run 'next' for guided actions or 'help' for full commands" in result.output


def test_tui_presenter_watch_failures_mode_filters_timeline() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("watch failures")

    assert result.output == "timeline watch mode enabled (mode=failures, last=40)"
    assert result.view.main_title == "Timeline Watch"
    assert result.view.main_text == "timeline is empty"


def test_tui_presenter_back_restores_default_main_panel_after_watch(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    presenter.run_command("watch")
    result = presenter.run_command("back")

    assert result.output == "main panel restored from watch mode"
    assert result.view.main_title == "Product Document"


def test_tui_presenter_watch_back_restores_previous_explicit_focus(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_and_run("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    presenter.run_command("inspect operations-traces")
    presenter.run_command("watch")
    result = presenter.run_command("back")

    assert result.output == "main panel restored from watch mode"
    assert result.view.main_title == "Operation Traces"
    assert '"trace_id"' in result.view.main_text


def test_tui_presenter_can_focus_operation_traces(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_and_run("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("inspect operations-traces")

    assert result.view.main_title == "Operation Traces"
    assert '"trace_id"' in result.view.main_text


def test_tui_presenter_can_focus_operations_diagnosis(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_and_run("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("inspect operations-diagnosis")

    assert result.view.main_title == "Operations Diagnosis"
    assert '"recommended_surface"' in result.view.main_text


def test_tui_presenter_supports_revise_and_reject_commands(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))

    revise_record = runtime.mission_control_service.create_mission("Build a user service")
    revise_presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=revise_record.mission_snapshot.mission_id,
    )
    revise_result = revise_presenter.run_command("revise tighten module boundary")

    reject_record = runtime.mission_control_service.create_mission("Build a billing service")
    reject_presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=reject_record.mission_snapshot.mission_id,
    )
    reject_result = reject_presenter.run_command("reject not aligned")

    assert revise_result.view.current_gate == "gate_a"
    assert revise_result.view.phase == "gate_a_pending"
    assert reject_result.view.status == "rejected"
    assert reject_result.view.current_gate is None


def test_tui_presenter_recover_workspace_success_path() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command(
        "recover-workspace T-3 retry retry after fixing scope drift"
    )

    assert result.view.main_title == "Workspaces"
    assert '"task_id": "T-3"' in result.output
    assert '"lifecycle_status": "active"' in result.output
    assert '"recommended_action": "open_workspace"' in result.output
    assert '"recovery_hint": "workspace was reopened for retry"' in result.output
    assert '"recovery_comments": "retry after fixing scope drift"' in result.output


def test_tui_presenter_recover_workspace_failure_path() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("recover-workspace T-2 retry")

    assert "error: workspace 'T-2' is not recoverable via retry" in result.output
    assert "hint: run 'next' for guided actions or 'help' for full commands" in result.output
    assert result.view.main_title == "Trace Tree trace-1"


def test_tui_presenter_surfaces_proposal_repository_qa_and_trace_tree_paths() -> None:
    presenter = _build_workspace_presenter(
        phase="governing",
        current_gate=GateName.GATE_C,
    )

    initial_view = presenter.build_view()
    repository_result = presenter.run_command("inspect repository-qa")
    trace_result = presenter.run_command("inspect operation-trace trace-1")
    proposal_result = presenter.run_command("inspect proposal P-1")

    assert initial_view.main_title == "Proposal P-1"
    assert "inspect proposal P-1" in initial_view.actions_text
    assert "inspect repository-qa" in initial_view.actions_text
    assert "inspect operation-trace trace-1" in initial_view.actions_text
    assert "recover-workspace T-3 retry" in initial_view.actions_text
    assert repository_result.view.main_title == "Repository QA"
    assert '"status": "fail"' in repository_result.view.main_text
    assert trace_result.view.main_title == "Trace Tree trace-1"
    assert '"root_span_id": "span-1"' in trace_result.view.main_text
    assert proposal_result.view.main_title == "Proposal P-1"
    assert '"proposal_id": "P-1"' in proposal_result.view.main_text


def test_tui_presenter_inspect_targets_lists_supported_selectors() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect targets")

    assert result.view.main_title == "Inspect Targets"
    assert '"selectors"' in result.output
    assert '"module-delivery-bundles"' in result.output
    assert '"operations-diagnosis"' in result.output
    assert '"task-interventions"' in result.output
    assert '"runtime-health"' in result.output
    assert '"runtime-layout"' in result.output
    assert '"operation-trace <trace_id>"' in result.output


def test_tui_presenter_next_surfaces_ranked_actions_with_reason() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("next")

    assert "next_phase: executing" in result.output
    assert "next_gate: none" in result.output
    assert "1. inspect task_tree -" in result.output
    assert "inspect operations-diagnosis" in result.output
    assert "recover-workspace <task_id> <retry|cleanup>" in result.output
    assert "next" in result.view.actions_text


def test_tui_presenter_builds_dashboard_summary_from_observation_surfaces() -> None:
    presenter = _build_workspace_presenter()

    view = presenter.build_view()

    assert view.dashboard.mission_title == "Upgrade the mission control desk"
    assert view.dashboard.metrics[0].label == "Progress"
    assert view.dashboard.current_stage_title == "S4 Execution & Verification"
    assert view.dashboard.evidence[0].label == "Execution"
    assert "workspace lifecycle still needs attention" in view.dashboard.system_status
    assert "inspect task_tree" in view.dashboard.next_action
    assert view.dashboard.timeline[0].title == "mission:created"


def test_tui_presenter_receives_live_event_from_subscription() -> None:
    presenter = _build_workspace_presenter()
    service = presenter.runtime.mission_control_service

    async def _exercise() -> dict[str, object] | None:
        waiter = asyncio.create_task(presenter.receive_next_event(timeout=0.5))
        await asyncio.sleep(0.01)
        service.emit_live_event(
            event_type="execution:blocked",
            payload={"status": "blocked", "task_id": "T-3"},
        )
        return await waiter

    event = asyncio.run(_exercise())

    assert event is not None
    assert event["event_type"] == "execution:blocked"
    assert "execution:blocked" in presenter.last_live_event


def test_tui_presenter_can_focus_runtime_health() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect runtime-health")

    assert result.view.main_title == "Runtime Health"
    assert '"severity": "warning"' in result.view.main_text


def test_tui_presenter_can_focus_runtime_layout() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect runtime-layout")

    assert result.view.main_title == "Runtime Layout"
    assert '"source_of_truth_keys"' in result.view.main_text


def test_tui_presenter_can_focus_brainstorm_markdown() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect brainstorm-markdown")

    assert result.view.main_title == "Brainstorm Markdown"
    assert "Brainstorm Review" in result.view.main_text
    assert "Product Strategist" in result.view.main_text
    assert "Start from bounded contracts and explicit acceptance." in result.view.main_text


def test_tui_presenter_renders_task_tree_as_tree_text() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect task_tree")

    assert result.view.main_title == "Task Tree"
    assert "Task Tree" in result.view.main_text
    assert "workspace branch [PASS]" in result.view.main_text
    assert "Investigate recovery path [PASS]" in result.view.main_text
    assert "Inspect retained workspace [FAIL]" in result.view.main_text
    assert "owned: tui/" in result.view.main_text
    assert "depends: T-1" in result.view.main_text


def test_tui_presenter_can_focus_gate_markdown() -> None:
    presenter = _build_workspace_presenter(
        phase="gate_a_pending",
        current_gate=GateName.GATE_A,
    )

    result = presenter.run_command("inspect gate-markdown")

    assert result.view.main_title == "Gate Markdown"
    assert "Gate Review" in result.view.main_text
    assert "Current gate: gate_a" in result.view.main_text
    assert "Check whether the human-readable evidence is sufficient." in result.view.main_text


def test_tui_presenter_can_focus_gate_markdown_audit() -> None:
    presenter = _build_workspace_presenter(
        phase="gate_a_pending",
        current_gate=GateName.GATE_A,
    )

    result = presenter.run_command("inspect gate-markdown-audit")

    assert result.view.main_title == "Gate Markdown Audit"
    assert "Gate Review Audit" in result.view.main_text
    assert "Current gate: gate_a" in result.view.main_text
    assert "Strategic Owner keeps the goal boundary explicit." in result.view.main_text


def test_tui_presenter_intervene_skip_outputs_structured_payload() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("intervene T-4 skip skip for now")

    assert result.view.main_title == "Task Interventions"
    assert '"task_id": "T-4"' in result.output
    assert '"action": "skip"' in result.output
    assert '"result": "task_skipped"' in result.output


def test_tui_presenter_intervene_rejects_invalid_action() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("intervene T-4 pause")

    assert "error: intervene action must be one of:" in result.output


def test_tui_presenter_unknown_command_suggests_closest_match() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("statsu")

    assert "did you mean 'status'" in result.output


def test_tui_presenter_unknown_inspect_selector_suggests_closest_match() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect opertions")

    assert "did you mean 'operations'" in result.output
    assert "inspect targets" in result.output


def test_tui_presenter_inspect_targets_lists_markdown_selectors() -> None:
    presenter = _build_workspace_presenter()

    result = presenter.run_command("inspect targets")

    assert '"brainstorm-markdown"' in result.output
    assert '"gate-markdown"' in result.output
    assert '"gate-markdown-audit"' in result.output
