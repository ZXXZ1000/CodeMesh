from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from codemesh.architecture import (
    ArchitectureApprovalVerdict,
    ArchitectureRole,
    ArchitectureService,
)
from codemesh.artifacts import ArtifactStore
from codemesh.decision import DecisionService
from codemesh.execution import (
    WORKSPACE_METADATA_FILENAME,
    ExecutionReport,
    ExecutionService,
    ExecutionStatus,
    RetryDirective,
    StubExecutor,
    WorkspaceLifecycleStatus,
    WorkspaceMergeBlockReason,
    WorkspaceRecoveryCommand,
    mark_task_workspace,
    mark_task_workspace_merge_blocked,
)
from codemesh.execution import workspace as workspace_module
from codemesh.gates import (
    CoverageStatus,
    DocumentationStatus,
    GateAction,
    GateDecision,
    GateName,
    ReviewStatus,
)
from codemesh.governance import GovernanceService, ProposalStatus
from codemesh.missions import (
    MissionControlError,
    MissionControlService,
    MissionNotFoundError,
    MissionPhase,
    MissionService,
    MissionStateRepository,
    MissionStatus,
    MissionTransitionError,
    MissionWorkflowService,
)
from codemesh.planning import PlanningService, PlanTemplate, TaskContract
from codemesh.qa import QAService


def build_control_service() -> MissionControlService:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=".",
        workspace_root=None,
        patch_root=None,
    )
    return MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
    )


def build_control_service_with_workspace(
    tmp_path,
) -> tuple[MissionControlService, Path, Path]:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    project_root = tmp_path / "project"
    project_root.mkdir()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=tmp_path / "state" / "patches",
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        workspace_root=workspace_root,
    )
    return service, project_root, workspace_root


def build_persistent_control_service_with_workspace(
    tmp_path,
) -> tuple[MissionControlService, Path, Path, Path]:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    project_root = tmp_path / "project"
    project_root.mkdir()
    state_root = tmp_path / "state"
    workspace_root = state_root / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=state_root / "patches",
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        state_repository=MissionStateRepository(state_root),
        workspace_root=workspace_root,
        project_root=project_root,
    )
    return service, project_root, workspace_root, state_root


class StubDecisionBundleService:
    def __init__(self, bundle) -> None:
        self._bundle = bundle

    def build_bundle(
        self,
        raw_request: str,
        coding_profile=None,
        revision_comments: tuple[str, ...] = (),
        progress_callback=None,
    ):
        del raw_request, coding_profile, revision_comments, progress_callback
        return self._bundle

    def get_system_prompt(self, role: str) -> str:
        return f"stub prompt for {role}"

    def get_strategic_system_prompt(self, role: str) -> str:
        return f"stub strategic prompt for {role}"


class StubArchitectureBundleService:
    def __init__(self, bundle) -> None:
        self._bundle = bundle

    def build_bundle(self, **kwargs):
        del kwargs
        return self._bundle

    def get_system_prompt(self, role) -> str:
        return f"stub architecture prompt for {role}"


def prepare_recovery_target(
    tmp_path,
) -> tuple[MissionControlService, Path, Path, str, TaskContract]:
    service, project_root, workspace_root = build_control_service_with_workspace(tmp_path)
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )
    contract = service.get_task_contracts(mission_id)[0]
    return service, project_root, workspace_root, mission_id, contract


def test_create_and_run_registers_completed_mission() -> None:
    service = build_control_service()

    record = service.create_and_run("Build a user service")
    module_count = len(service.get_option_memo(record.mission_snapshot.mission_id).modules)

    assert record.mission_snapshot.status == MissionStatus.COMPLETED
    assert record.acceptance_summary.accepted is True
    assert record.artifact_refs.mission_brief_id.startswith("mission_brief:")
    assert record.artifact_refs.product_document_id.startswith("product_document:")
    assert len(record.artifact_refs.execution_report_ids) == module_count * 3
    assert record.mission_snapshot.phase == MissionPhase.COMPLETED


def test_list_and_get_missions_return_copied_records() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")

    listed = service.list_missions()
    fetched = service.get_mission(record.mission_snapshot.mission_id)

    assert len(listed) == 1
    assert listed[0].mission_snapshot.mission_id == record.mission_snapshot.mission_id
    assert fetched.mission_snapshot.mission_id == record.mission_snapshot.mission_id
    assert fetched is not record


def test_delete_mission_removes_record_and_future_lookup_fails() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")
    mission_id = record.mission_snapshot.mission_id

    deleted = service.delete_mission(mission_id)

    assert deleted == {"mission_id": mission_id, "deleted": True}
    assert service.list_missions() == ()
    with pytest.raises(MissionNotFoundError):
        service.get_mission(mission_id)


def test_get_operations_diagnosis_returns_structured_summary_diagnosis() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")

    diagnosis = service.get_operations_diagnosis(record.mission_snapshot.mission_id)

    assert diagnosis.recommended_surface.value in {
        "timeline",
        "repository_qa_report",
        "execution_reports",
        "operation_trace_tree",
        "governance",
    }
    assert diagnosis.severity.value in {"healthy", "warning", "critical"}


def test_create_mission_stops_at_gate_a_pending() -> None:
    service = build_control_service()

    record = service.create_mission("Build a user service")

    assert record.mission_snapshot.phase == MissionPhase.GATE_A_PENDING
    assert record.mission_snapshot.current_gate == GateName.GATE_A
    assert record.acceptance_summary.accepted is False
    assert record.artifact_refs.task_tree_id is None


def test_create_mission_emits_stage_completion_and_gate_a_approval_signals() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    timeline = service.get_timeline(mission_id)

    convergence_started = next(
        event
        for event in timeline
        if event.event_type == "stage:started"
        and event.payload["stage_id"] == "strategy_product_convergence"
    )
    convergence_progress = next(
        event
        for event in timeline
        if event.event_type == "stage:progress"
        and event.payload["stage_id"] == "strategy_product_convergence"
    )
    gate_a_package_ready = next(
        event
        for event in timeline
        if event.event_type == "artifact:ready"
        and event.payload["artifact_kind"] == "gate_a_review_package"
    )
    convergence_complete = next(
        event
        for event in timeline
        if event.event_type == "stage:completed"
        and event.payload["stage_id"] == "strategy_product_convergence"
    )
    approval_requested = next(
        event
        for event in timeline
        if event.event_type == "approval:requested"
        and event.payload["gate_id"] == "gate_a"
    )

    assert convergence_started.payload["next_action"] == "wait_for_gate_a_review_package"
    assert convergence_progress.payload["role_id"]
    assert convergence_progress.event_id > convergence_started.event_id
    assert gate_a_package_ready.payload["inspect_target"] == "gate-package"
    assert gate_a_package_ready.payload["api_path"].endswith(
        f"/missions/{mission_id}/gates/gate_a"
    )
    assert created.artifact_refs.gate_a_markdown_id in gate_a_package_ready.payload["artifact_refs"]
    assert convergence_complete.payload["next_action"] == "review_gate_a"
    assert convergence_complete.payload["_event_context"]["status"] == "completed"
    assert approval_requested.payload["next_action"] == "approve_revise_or_reject_gate_a"
    assert approval_requested.payload["requires_human"] is True
    assert approval_requested.payload["_event_context"]["status"] == "requested"


def test_goal_brief_and_task_traceability_stay_linked_to_mission_goal() -> None:
    service = build_control_service()

    record = service.create_mission("Build a user service")
    mission_id = record.mission_snapshot.mission_id
    goal_brief = service.get_goal_brief(mission_id)
    product_document = service.get_product_document(mission_id)

    assert goal_brief.goal == "Build a user service"
    assert goal_brief.in_scope
    assert goal_brief.out_of_scope
    assert goal_brief.risk_boundaries
    assert product_document.goal == "Build a user service"
    assert product_document.recommended_option

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(),
    )
    architecture_document = service.get_architecture_document(mission_id)
    goal_brief = service.get_goal_brief(mission_id)
    contracts = service.get_task_contracts(mission_id)
    module_bundles = service.get_module_delivery_bundles(mission_id)

    assert contracts
    assert gate_b_record.artifact_refs.goal_brief_id == f"goal_brief:{mission_id}"
    assert (
        gate_b_record.artifact_refs.product_execution_mapping_id
        == f"product_execution_mapping:{mission_id}"
    )
    assert architecture_document.goal == "Build a user service"
    assert architecture_document.product_document_ref == f"product_document:{mission_id}"
    assert architecture_document.module_responsibilities
    assert goal_brief.approved_product_modules == ("app", "api")
    assert goal_brief.execution_modules == ("app", "api")
    assert goal_brief.product_execution_mapping_ref == f"product_execution_mapping:{mission_id}"
    assert goal_brief.module_traceability[0].startswith("app -> app [direct]")
    assert goal_brief.module_traceability[1].startswith("api -> api [direct]")
    assert all(
        contract.traceability.mission_brief_ref == f"mission_brief:{mission_id}"
        for contract in contracts
    )
    assert all(
        contract.traceability.architecture_document_ref
        == f"architecture_document:{mission_id}"
        for contract in contracts
    )
    assert all(
        contract.traceability.product_document_ref == f"product_document:{mission_id}"
        for contract in contracts
    )
    assert all(
        contract.traceability.goal_brief_ref == f"goal_brief:{mission_id}"
        for contract in contracts
    )
    assert all(
        contract.traceability.product_execution_mapping_ref
        == f"product_execution_mapping:{mission_id}"
        for contract in contracts
    )
    assert contracts[0].traceability.product_scope_refs == ("app",)
    assert contracts[3].traceability.product_scope_refs == ("api",)
    assert contracts[0].context_contract.approved_artifact_refs == (
        f"option_memo:{mission_id}",
        f"mission_brief:{mission_id}",
        f"product_document:{mission_id}",
        f"goal_brief:{mission_id}",
        f"architecture_document:{mission_id}",
        f"product_execution_mapping:{mission_id}",
    )
    assert any(contract.filesystem_scope.forbidden_paths for contract in contracts)
    assert module_bundles
    assert gate_b_record.artifact_refs.module_delivery_bundle_ids
    assert all(bundle.child_deliveries for bundle in module_bundles)


def test_gate_a_approval_emits_architecture_completion_and_gate_b_signals() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    timeline = service.get_timeline(mission_id)

    approval_resolved = next(
        event
        for event in timeline
        if event.event_type == "approval:resolved"
        and event.payload["gate_id"] == "gate_a"
    )
    stage_started = next(
        event
        for event in timeline
        if event.event_type == "stage:started"
        and event.payload["stage_id"] == "architecture_convergence"
    )
    stage_progress = next(
        event
        for event in timeline
        if event.event_type == "stage:progress"
        and event.payload["stage_id"] == "architecture_convergence"
    )
    gate_b_ready = next(
        event
        for event in timeline
        if event.event_type == "artifact:ready"
        and event.payload["artifact_kind"] == "gate_b_review_package"
    )
    gate_b_requested = next(
        event
        for event in timeline
        if event.event_type == "approval:requested"
        and event.payload["gate_id"] == "gate_b"
    )

    assert approval_resolved.payload["action"] == "approve"
    assert approval_resolved.payload["next_action"] == "watch_architecture_convergence"
    assert stage_started.payload["stage_kind"] == "convergence"
    assert stage_progress.payload["role_id"]
    assert stage_progress.event_id > stage_started.event_id
    assert gate_b_ready.payload["api_path"].endswith(f"/missions/{mission_id}/gates/gate_b")
    assert gate_b_requested.payload["next_action"] == "approve_revise_or_reject_gate_b"
    assert gate_b_requested.payload["requires_human"] is True


def test_gate_b_approval_emits_execution_and_completion_signals() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(),
    )
    timeline = service.get_timeline(mission_id)

    stage_ids = {
        event.payload["stage_id"]
        for event in timeline
        if event.event_type in {"stage:started", "stage:completed"}
        and isinstance(event.payload.get("stage_id"), str)
    }
    artifact_kinds = {
        event.payload["artifact_kind"]
        for event in timeline
        if event.event_type == "artifact:ready"
        and isinstance(event.payload.get("artifact_kind"), str)
    }
    mission_completed = next(
        event for event in timeline if event.event_type == "mission:completed"
    )

    assert "planning_contracts_ready" in stage_ids
    assert "execution_delivery" in stage_ids
    assert "upward_review" in stage_ids
    assert "goal_brief" in artifact_kinds
    assert "planning_contract_bundle" in artifact_kinds
    assert "execution_delivery_bundle" in artifact_kinds
    assert "upward_review_chain" in artifact_kinds
    assert mission_completed.payload["next_action"] == "inspect_snapshot_and_delivery"
    assert mission_completed.payload["_event_context"]["status"] == "completed"
    assert "approval:requested" not in {
        event.event_type
        for event in timeline
        if event.payload.get("gate_id") == "gate_c"
    }


def test_gate_c_decision_emits_final_completion_signals() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )

    gate_c_requested = next(
        event
        for event in service.get_timeline(mission_id)
        if event.event_type == "approval:requested"
        and event.payload["gate_id"] == "gate_c"
    )
    assert gate_b_record.mission_snapshot.current_gate == GateName.GATE_C
    assert gate_c_requested.payload["api_path"].endswith(f"/missions/{mission_id}/gates/gate_c")

    proposal_id = service.get_proposals(mission_id)[0].proposal_id
    service.decide_proposal(mission_id, proposal_id, action=GateAction.APPROVE)
    timeline = service.get_timeline(mission_id)

    gate_c_resolved = next(
        event
        for event in timeline
        if event.event_type == "approval:resolved"
        and event.payload["gate_id"] == "gate_c"
        and event.payload.get("proposal_id") == proposal_id
    )
    upward_review_complete = next(
        event
        for event in timeline
        if event.event_type == "stage:completed"
        and event.payload["stage_id"] == "upward_review"
    )
    mission_completed = next(
        event for event in timeline if event.event_type == "mission:completed"
    )

    assert gate_c_resolved.payload["action"] == "approve"
    assert upward_review_complete.payload["next_action"] == "inspect_acceptance_summary"
    assert mission_completed.payload["summary"].startswith("Mission completed")


def test_mission_control_exposes_organization_blueprint() -> None:
    service = build_control_service()

    blueprint = service.get_organization_blueprint()

    assert blueprint.artifact_type == "organization_blueprint"
    assert blueprint.identity == "CodeMesh Builder"
    assert blueprint.layers[0].layer_id == "H0"
    assert blueprint.layers[-1].layer_id == "L6"


def test_get_task_workspace_reports_cleaned_workspace_reason(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    project_root = tmp_path / "project"
    project_root.mkdir()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=tmp_path / "state" / "patches",
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        workspace_root=workspace_root,
    )
    record = service.create_mission("Build a user service")
    workspace_path = workspace_root / record.mission_snapshot.mission_id / "task-1"
    workspace_path.mkdir(parents=True)
    mark_task_workspace(
        workspace_root=workspace_path,
        lifecycle_status=WorkspaceLifecycleStatus.CLEANED,
        reason="cleanup_completed",
        persist_tombstone=True,
    )
    workspace_path.rmdir()

    with pytest.raises(MissionControlError, match="has already been cleaned"):
        service.get_task_workspace(record.mission_snapshot.mission_id, "task-1")


def test_get_task_workspace_returns_metadata_when_present(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=tmp_path / "project",
        workspace_root=workspace_root,
        patch_root=None,
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        workspace_root=workspace_root,
    )
    record = service.create_mission("Build a user service")
    workspace_path = workspace_root / record.mission_snapshot.mission_id / "task-1"
    workspace_path.mkdir(parents=True)
    (workspace_path / ".codemesh-workspace.json").write_text(
        json.dumps({"workspace_state": "active", "workspace_mode": "copy"}),
        encoding="utf-8",
    )

    payload = service.get_task_workspace(record.mission_snapshot.mission_id, "task-1")

    assert payload["task_id"] == "task-1"
    assert payload["workspace_path"] == str(workspace_path.resolve())
    assert payload["workspace_openable"] is True
    assert payload["recovery_action"] == "none"
    assert payload["recovery_state"] == "live"
    assert payload["retry_safe"] is False
    assert payload["cleanup_safe"] is False
    assert payload["manual_resolution_required"] is False
    assert payload["terminal"] is False
    assert payload["recommended_action"] == "inspect_workspaces"
    assert payload["recovery_hint"] == (
        "workspace lifecycle is unknown; inspect metadata before taking action"
    )
    assert payload["metadata"]["workspace_state"] == "active"
    assert payload["metadata"]["workspace_mode"] == "copy"
    assert payload["metadata"]["recovery_action"] == "none"
    assert payload["metadata"]["recovery_state"] == "live"
    assert payload["metadata"]["openable"] is True
    assert payload["metadata"]["retry_safe"] is False
    assert payload["metadata"]["cleanup_safe"] is False
    assert payload["metadata"]["manual_resolution_required"] is False
    assert payload["metadata"]["terminal"] is False


def test_list_task_workspaces_includes_cleaned_tombstones(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=tmp_path / "project",
        workspace_root=workspace_root,
        patch_root=None,
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        workspace_root=workspace_root,
    )
    record = service.create_mission("Build a user service")
    mission_workspace_root = workspace_root / record.mission_snapshot.mission_id

    active_workspace = mission_workspace_root / "task-active"
    active_workspace.mkdir(parents=True)
    (active_workspace / ".codemesh-workspace.json").write_text(
        json.dumps({"lifecycle_status": "active", "workspace_exists": True}),
        encoding="utf-8",
    )

    cleaned_workspace = mission_workspace_root / "task-cleaned"
    cleaned_workspace.mkdir(parents=True)
    mark_task_workspace(
        workspace_root=cleaned_workspace,
        lifecycle_status=WorkspaceLifecycleStatus.CLEANED,
        reason="cleanup_completed",
        persist_tombstone=True,
    )
    cleaned_workspace.rmdir()

    workspaces = service.list_task_workspaces(record.mission_snapshot.mission_id)

    assert [entry["task_id"] for entry in workspaces] == ["task-active", "task-cleaned"]
    assert workspaces[0]["metadata"]["workspace_exists"] is True
    assert workspaces[0]["lifecycle_status"] == "active"
    assert workspaces[0]["workspace_openable"] is True
    assert workspaces[0]["recommended_action"] == "open_workspace"
    assert workspaces[1]["metadata"]["workspace_exists"] is False
    assert workspaces[1]["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value
    assert workspaces[1]["workspace_openable"] is False
    assert workspaces[1]["recommended_action"] == "retry_to_recreate"
    assert workspaces[1]["metadata"]["finalized_reason"] == "cleanup_completed"
    assert "cleanup_completed" in workspaces[1]["recovery_hint"]


def test_list_task_workspaces_exposes_merge_blocked_recovery_hint(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=tmp_path / "project",
        workspace_root=workspace_root,
        patch_root=None,
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        workspace_root=workspace_root,
    )
    record = service.create_mission("Build a user service")
    workspace_path = workspace_root / record.mission_snapshot.mission_id / "task-merge-blocked"
    workspace_path.mkdir(parents=True)
    mark_task_workspace(
        workspace_root=workspace_path,
        lifecycle_status=WorkspaceLifecycleStatus.MERGE_BLOCKED,
        merge_block_reason=None,
        merge_block_detail="git merge failed because target branch drifted",
    )

    payload = service.get_task_workspace(
        record.mission_snapshot.mission_id,
        "task-merge-blocked",
    )

    assert payload["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert payload["workspace_openable"] is True
    assert payload["recommended_action"] == "inspect_and_resolve"
    assert payload["recovery_hint"] == "git merge failed because target branch drifted"


def test_get_task_workspace_marks_retryable_merge_block_reason(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=tmp_path / "project",
        workspace_root=workspace_root,
        patch_root=None,
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        workspace_root=workspace_root,
    )
    record = service.create_mission("Build a user service")
    workspace_path = workspace_root / record.mission_snapshot.mission_id / "task-retryable"
    workspace_path.mkdir(parents=True)
    mark_task_workspace_merge_blocked(
        workspace_root=workspace_path,
        reason=WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH,
        detail="target branch mismatch",
    )

    payload = service.get_task_workspace(
        record.mission_snapshot.mission_id,
        "task-retryable",
    )

    assert payload["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert payload["recovery_action"] == "retry"
    assert payload["recovery_state"] == "retryable"
    assert payload["retry_safe"] is True
    assert payload["manual_resolution_required"] is False
    assert payload["recommended_action"] == "retry_from_workspace"
    assert payload["recovery_hint"] == (
        "workspace merge is retryable after checking out target_branch at project_root"
    )


def test_recover_task_workspace_retry_merges_target_branch_mismatch_workspace(
    tmp_path,
    monkeypatch,
) -> None:
    (
        service,
        project_root,
        workspace_root,
        mission_id,
        contract,
    ) = prepare_recovery_target(tmp_path)
    workspace_path = workspace_root / mission_id / contract.task_id
    workspace_path.mkdir(parents=True, exist_ok=True)
    branch_name = f"task/{contract.task_id}"
    (workspace_path / WORKSPACE_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "mission_id": mission_id,
                "task_id": contract.task_id,
                "project_root": str(project_root),
                "workspace_root": str(workspace_path),
                "owned_paths": list(contract.filesystem_scope.owned_paths),
                "base_snapshot": {},
                "merge_strategy": "task_branch",
                "target_branch": "main",
                "branch_name": branch_name,
                "workspace_mode": "git_worktree",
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
        if root == workspace_path and args == ("status", "--short"):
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
        if root == project_root and args == ("merge-base", "main", branch_name):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="base-commit\n",
                stderr="",
            )
        if root == project_root and args == ("rev-parse", branch_name):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="task-commit\n",
                stderr="",
            )
        if root == project_root and args == ("merge", "--no-ff", "--no-edit", branch_name):
            return subprocess.CompletedProcess(
                args=("git",),
                returncode=0,
                stdout="",
                stderr="",
            )
        raise AssertionError(f"unexpected git command: root={root} args={args}")

    monkeypatch.setattr(workspace_module, "_run_git_command", fake_run_git_command)

    payload = service.recover_task_workspace(
        mission_id,
        contract.task_id,
        action=WorkspaceRecoveryCommand.RETRY,
    )

    assert payload["lifecycle_status"] == WorkspaceLifecycleStatus.MERGED.value
    assert payload["recovery_state"] == "cleanup_ready"
    assert payload["cleanup_safe"] is True
    assert payload["recommended_action"] == "review_merge_result"
    assert service.get_task_workspace(mission_id, contract.task_id)["lifecycle_status"] == (
        WorkspaceLifecycleStatus.MERGED.value
    )


def test_recover_task_workspace_retry_rejects_non_retryable_merge_block(tmp_path) -> None:
    (
        service,
        _project_root,
        workspace_root,
        mission_id,
        contract,
    ) = prepare_recovery_target(tmp_path)
    workspace_path = workspace_root / mission_id / contract.task_id
    mark_task_workspace_merge_blocked(
        workspace_root=workspace_path,
        reason=WorkspaceMergeBlockReason.GIT_MERGE_FAILED,
        detail="merge conflict",
    )

    with pytest.raises(MissionControlError, match="retryable merge_blocked"):
        service.recover_task_workspace(
            mission_id,
            contract.task_id,
            action="retry",
        )


def test_recover_task_workspace_cleanup_returns_finalized_payload(tmp_path) -> None:
    (
        service,
        _project_root,
        workspace_root,
        mission_id,
        contract,
    ) = prepare_recovery_target(tmp_path)
    workspace_path = workspace_root / mission_id / contract.task_id
    mark_task_workspace(
        workspace_root=workspace_path,
        lifecycle_status=WorkspaceLifecycleStatus.MERGED,
        merged_paths=contract.filesystem_scope.owned_paths,
        reason="merge_completed",
    )

    payload = service.recover_task_workspace(
        mission_id,
        contract.task_id,
        action=WorkspaceRecoveryCommand.CLEANUP,
    )

    assert payload["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value
    assert payload["recovery_state"] == "finalized"
    assert payload["terminal"] is True
    assert payload["workspace_openable"] is False
    with pytest.raises(MissionControlError, match="has already been cleaned"):
        service.get_task_workspace(mission_id, contract.task_id)
    finalized = service.get_task_workspace(
        mission_id,
        contract.task_id,
        include_finalized=True,
    )
    assert finalized["lifecycle_status"] == WorkspaceLifecycleStatus.CLEANED.value


def test_recover_task_workspace_cleanup_rejects_retained_workspace(tmp_path) -> None:
    (
        service,
        _project_root,
        _workspace_root,
        mission_id,
        contract,
    ) = prepare_recovery_target(tmp_path)

    with pytest.raises(MissionControlError, match="cleanup_ready or terminal"):
        service.recover_task_workspace(
            mission_id,
            contract.task_id,
            action="cleanup",
        )


def test_gate_a_approve_records_workspace_lifecycle_events(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    project_root = tmp_path / "project"
    project_root.mkdir()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=tmp_path / "state" / "patches",
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        workspace_root=workspace_root,
    )
    created = service.create_mission("Build a user service")

    service.decide_gate(
        created.mission_snapshot.mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        created.mission_snapshot.mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )
    timeline = service.get_timeline(created.mission_snapshot.mission_id)
    lifecycle_events = [
        event
        for event in timeline
        if event.event_type == "workspace:lifecycle"
    ]

    assert lifecycle_events
    assert lifecycle_events[0].payload["lifecycle_status"] == "retained"
    assert lifecycle_events[0].payload["finalized_reason"] == "execution_blocked"


def test_gate_a_revise_rebuilds_decision_artifacts_and_reopens_gate_a() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    revised = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Add governance and QA review to the architecture decision",
        ),
    )
    packet = service.get_gate_packet(mission_id, GateName.GATE_A)

    assert revised.mission_snapshot.phase == MissionPhase.GATE_A_PENDING
    assert revised.mission_snapshot.current_gate == GateName.GATE_A
    assert revised.acceptance_summary.accepted is False
    assert "governance" in service.get_option_memo(mission_id).modules
    assert "qa" in service.get_option_memo(mission_id).modules
    assert packet.last_decision is not None
    assert packet.last_decision.action == GateAction.REVISE
    assert (
        packet.decision_history[-1].comments
        == "Add governance and QA review to the architecture decision"
    )
    assert any(
        event.event_type == "decision:reconverged"
        for event in service.get_timeline(mission_id)
    )


def test_gate_a_revise_keeps_history_and_reconverges_incrementally() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    initial_brief_id = created.artifact_refs.mission_brief_id
    initial_product_document_id = created.artifact_refs.product_document_id
    initial_memo_id = created.artifact_refs.option_memo_id
    initial_markdown_id = created.artifact_refs.gate_a_markdown_id

    first = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="First revise: add QA visibility.",
        ),
    )
    first_brief_id = first.artifact_refs.mission_brief_id
    first_product_document_id = first.artifact_refs.product_document_id
    first_memo_id = first.artifact_refs.option_memo_id
    first_markdown_id = first.artifact_refs.gate_a_markdown_id

    second = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Second revise: prioritize governance policies.",
        ),
    )
    second_brief_id = second.artifact_refs.mission_brief_id
    second_product_document_id = second.artifact_refs.product_document_id
    second_memo_id = second.artifact_refs.option_memo_id
    second_markdown_id = second.artifact_refs.gate_a_markdown_id
    second_memo = service.get_option_memo(mission_id)
    timeline = service.get_timeline(mission_id)

    assert first_brief_id != initial_brief_id
    assert first_product_document_id != initial_product_document_id
    assert first_memo_id != initial_memo_id
    assert first_markdown_id != initial_markdown_id
    assert second_brief_id != first_brief_id
    assert second_product_document_id != first_product_document_id
    assert second_memo_id != first_memo_id
    assert second_markdown_id != first_markdown_id
    assert second_brief_id.endswith(":rev:2")
    assert second_product_document_id.endswith(":rev:2")
    assert second_memo_id.endswith(":rev:2")
    assert second_markdown_id.endswith(":rev:2")
    assert "Second revise: prioritize governance policies." in second_memo.rationale
    assert "First revise: add QA visibility." in second_memo.rationale
    assert (
        second_memo.rationale.index("Second revise: prioritize governance policies.")
        < second_memo.rationale.index("First revise: add QA visibility.")
    )
    assert initial_brief_id in second.mission_snapshot.artifact_ids
    assert initial_product_document_id in second.mission_snapshot.artifact_ids
    assert second_brief_id in second.mission_snapshot.artifact_ids
    assert second_product_document_id in second.mission_snapshot.artifact_ids
    assert initial_markdown_id in second.mission_snapshot.artifact_ids
    assert second_markdown_id in second.mission_snapshot.artifact_ids
    reconverged_events = [event for event in timeline if event.event_type == "decision:reconverged"]
    assert len(reconverged_events) == 2
    assert reconverged_events[-1].payload["revision_iteration"] == 2


def test_control_service_exposes_human_readable_gate_a_markdown() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")

    markdown = service.get_gate_markdown(created.mission_snapshot.mission_id, GateName.GATE_A)
    audit_markdown = service.get_gate_markdown_audit(
        created.mission_snapshot.mission_id,
        GateName.GATE_A,
    )

    assert markdown.startswith("# Gate A Review - ")
    assert "## Product Document" in markdown
    assert "### Problem Statement" in markdown
    assert "### Recommended Path" in markdown
    assert "## Goal Brief" in markdown
    assert "## Strategic Anchor" in markdown
    assert "## Decision Trace" in markdown
    assert "## Main Risks" in markdown
    assert "## Evidence" in markdown
    assert "### Strategic Roles" in markdown
    assert "### Product Roles" in markdown
    assert "### Product Strategist" in markdown
    assert "#### Role Response" in markdown
    assert "## Decision Conclusion" in markdown
    assert "### Acceptance Targets" in markdown
    assert "## Consequences" in markdown
    assert "#### Role System Prompt" not in markdown
    assert "You are the Product Strategist." not in markdown
    assert "#### Role System Prompt" in audit_markdown
    assert "You are the Product Strategist." in audit_markdown


def test_gate_markdown_audit_artifacts_are_tracked_separately() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    gate_a_packet = service.get_gate_packet(mission_id, GateName.GATE_A)

    assert created.artifact_refs.gate_a_markdown_audit_id == (
        f"gate_a_review_markdown_audit:{mission_id}"
    )
    assert (
        gate_a_packet.artifact_refs["gate_a_markdown_audit_id"]
        == created.artifact_refs.gate_a_markdown_audit_id
    )

    approved = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_packet = service.get_gate_packet(mission_id, GateName.GATE_B)

    assert approved.artifact_refs.gate_b_markdown_audit_id == (
        f"gate_b_review_markdown_audit:{mission_id}"
    )
    assert (
        gate_b_packet.artifact_refs["gate_b_markdown_audit_id"]
        == approved.artifact_refs.gate_b_markdown_audit_id
    )
    assert "```text" in service.get_gate_markdown_audit(mission_id, GateName.GATE_B)
    assert "```text" not in service.get_gate_markdown(mission_id, GateName.GATE_B)


def test_gate_a_revise_then_approve_plans_from_latest_revised_bundle() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Add governance and executor workspace review to the architecture slice.",
        ),
    )
    approved = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    revised_modules = service.get_option_memo(mission_id).modules
    planned_modules = tuple(
        dict.fromkeys(
            contract.module for contract in service.get_task_contracts(mission_id)
        )
    )

    assert approved.mission_snapshot.current_gate == GateName.GATE_B
    assert approved.planning_modules == revised_modules
    assert planned_modules == revised_modules
    assert revised_modules != ("app", "api")
    assert "governance" in revised_modules


def test_single_module_override_becomes_the_approved_product_scope() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service", module="qa")
    mission_id = created.mission_snapshot.mission_id
    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    gate_b_packet = service.get_gate_packet(mission_id, GateName.GATE_B)

    assert created.planning_modules == ("qa",)
    assert gate_a_record.mission_snapshot.current_gate == GateName.GATE_B
    assert gate_b_record.mission_snapshot.phase == MissionPhase.COMPLETED
    assert tuple(contract.module for contract in service.get_task_contracts(mission_id)) == (
        "qa",
        "qa",
        "qa",
    )
    assert gate_b_packet.review_package.product_document.recommended_modules == ("qa",)
    assert gate_b_packet.review_package.architecture_document.approved_product_modules == ("qa",)
    assert gate_b_packet.review_package.product_execution_mapping.uncovered_product_modules == ()


def test_modules_override_persists_from_create_to_gate_a_execution() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service", modules=("app", "api"))
    mission_id = created.mission_snapshot.mission_id
    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )

    assert created.planning_modules == ("app", "api")
    assert gate_a_record.planning_modules == ("app", "api")
    assert tuple(contract.module for contract in service.get_task_contracts(mission_id)) == (
        "app",
        "app",
        "app",
        "api",
        "api",
        "api",
    )
    assert len(service.get_branch_acceptance_reports(mission_id)) == 2


@pytest.mark.parametrize(
    ("raw_template", "expected_template"),
    (
        ("cli_tool", PlanTemplate.CLI_TOOL),
        ("contract_freeze", PlanTemplate.CONTRACT_FREEZE),
    ),
)
def test_plan_template_override_persists_from_create_to_gate_a_execution(
    raw_template: str,
    expected_template: PlanTemplate,
) -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service", plan_template=raw_template)
    mission_id = created.mission_snapshot.mission_id
    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert created.planning_template == expected_template
    assert gate_a_record.planning_template == expected_template
    assert all(
        contract.plan_template == expected_template
        for contract in service.get_task_contracts(mission_id)
    )


def test_gate_decisions_advance_from_gate_a_to_gate_b_to_completed() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    assert gate_a_record.mission_snapshot.phase == MissionPhase.GATE_B_PENDING
    assert gate_a_record.mission_snapshot.current_gate == GateName.GATE_B
    assert gate_a_record.acceptance_summary.accepted is False

    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    assert gate_b_record.mission_snapshot.phase == MissionPhase.COMPLETED
    assert gate_b_record.mission_snapshot.status == MissionStatus.COMPLETED
    assert gate_b_record.governance_summary.decisions


def test_gate_a_revise_rebuilds_decision_bundle_and_reopens_gate_a() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    revised = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Add governance policy review and execution workspace tracing.",
        ),
    )
    memo = service.get_option_memo(mission_id)
    packet = service.get_gate_packet(mission_id, GateName.GATE_A)

    assert revised.mission_snapshot.phase == MissionPhase.GATE_A_PENDING
    assert revised.mission_snapshot.current_gate == GateName.GATE_A
    assert revised.acceptance_summary.accepted is False
    assert memo.modules == ("app", "api", "execution", "governance")
    assert "Human revise guidance:" in memo.rationale
    assert "human_revision_guidance_applied" in service.get_brief(mission_id).constraints
    assert packet.last_decision is not None
    assert packet.last_decision.action == GateAction.REVISE
    assert packet.decision_history[-1].comments == (
        "Add governance policy review and execution workspace tracing."
    )


def test_get_mission_exposes_governance_summary_after_gate_b_approval() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    completed = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    fetched = service.get_mission(mission_id)

    assert fetched.governance_summary == completed.governance_summary
    assert len(fetched.governance_summary.decisions) == 1
    assert fetched.governance_summary.failures == ()
    assert fetched.governance_summary.proposals == ()


def test_gate_c_decision_rejects_mission_not_waiting_on_gate_c() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    with pytest.raises(MissionTransitionError, match="waiting on"):
        service.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_C, action=GateAction.APPROVE),
        )

    assert service.get_mission(mission_id).mission_snapshot.current_gate == GateName.GATE_A


def test_gate_b_opens_gate_c_when_governance_proposal_is_present() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )

    assert gate_b_record.mission_snapshot.phase == MissionPhase.GOVERNING
    assert gate_b_record.mission_snapshot.current_gate == GateName.GATE_C
    assert len(gate_b_record.governance_summary.proposals) == 1
    assert gate_b_record.governance_summary.failures
    assert gate_b_record.governance_summary.failures[0].artifact_refs


def test_gate_c_decision_completes_mission_after_proposal_resolution() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )
    proposal = gate_b_record.governance_summary.proposals[0]

    completed = service.decide_proposal(
        mission_id,
        proposal.proposal_id,
        action=GateAction.APPROVE,
        comments="promote the rule",
    )

    assert completed.mission_snapshot.phase == MissionPhase.COMPLETED
    assert completed.mission_snapshot.status == MissionStatus.COMPLETED
    assert completed.governance_summary.proposals[0].status == ProposalStatus.APPROVED


def test_control_service_exposes_brief_cards_memo_and_acceptance() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")
    mission_id = record.mission_snapshot.mission_id

    brief = service.get_brief(mission_id)
    cards = service.get_cards(mission_id)
    memo = service.get_option_memo(mission_id)
    acceptance = service.get_acceptance(mission_id)

    assert brief.goal == "Build a user service"
    assert len(cards) == 4
    assert memo.recommended_option
    assert memo.modules == ("app", "api")
    assert acceptance.accepted is True


def test_control_service_exposes_gate_a_packet() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")

    packet = service.get_gate_packet(created.mission_snapshot.mission_id, GateName.GATE_A)

    assert packet.gate == GateName.GATE_A
    assert packet.status.value == "waiting"
    assert packet.allowed_actions == (
        GateAction.APPROVE,
        GateAction.REVISE,
        GateAction.REJECT,
    )
    assert packet.artifact_refs["mission_brief_id"].startswith("mission_brief:")
    assert packet.artifact_refs["product_document_id"].startswith("product_document:")
    assert packet.decision_history == ()
    assert packet.review_package.product_document.goal == "Build a user service"
    assert packet.review_package.brief.goal == "Build a user service"
    assert packet.review_package.option_memo.recommended_option
    assert len(packet.review_package.cards) == 4


def test_control_service_exposes_gate_b_packet_after_gate_a_approval() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)

    assert packet.gate == GateName.GATE_B
    assert packet.status.value == "waiting"
    assert packet.last_decision is None
    assert packet.decision_history == ()
    assert packet.review_package.product_document.goal == "Build a user service"
    assert packet.review_package.architecture_document.goal == "Build a user service"
    assert packet.review_package.architecture_document.approved_product_modules == ("app", "api")
    assert packet.review_package.architecture_document.review_synthesis
    assert packet.review_package.architecture_document.approval_recommendation is not None
    assert packet.review_package.architecture_document.review_risks
    assert packet.review_package.product_execution_mapping.summary
    assert packet.review_package.product_execution_mapping.execution_modules == ("app", "api")
    assert packet.review_package.product_execution_mapping.entries[0].product_scope_refs == (
        "app",
    )
    assert packet.review_package.oss_leverage_memo is not None
    assert len(packet.review_package.cards) == 7
    assert packet.review_package.goal_brief_preview.goal == "Build a user service"
    assert len(packet.review_package.gate_b_checklist.requirement_coverage) > 0
    assert len(packet.review_package.gate_b_checklist.documentation_check) > 0
    documented_items = {
        item.item for item in packet.review_package.gate_b_checklist.documentation_check
    }
    assert "architecture document declares module responsibilities" in documented_items
    assert "architecture review includes role evidence cards" in documented_items
    assert (
        service.get_artifact_refs(mission_id).product_execution_mapping_id
        == f"product_execution_mapping:{mission_id}"
    )


def test_gate_b_summary_and_markdown_preserve_explicit_modules_override() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build a user service",
        modules=("api", "missions", "tui"),
    )
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)
    markdown = service.get_gate_markdown(mission_id, GateName.GATE_B)
    architecture_document = packet.review_package.architecture_document

    assert architecture_document.approved_product_modules == ("api", "missions", "tui")
    assert architecture_document.recommended_modules == ("api", "missions", "tui")
    assert packet.review_package.product_execution_mapping.execution_modules == (
        "api",
        "missions",
        "tui",
    )
    assert packet.review_package.product_execution_mapping.entries[0].product_scope_refs == (
        "api",
    )
    assert packet.review_package.product_execution_mapping.entries[1].product_scope_refs == (
        "missions",
    )
    assert packet.review_package.product_execution_mapping.uncovered_product_modules == ()
    assert packet.summary.startswith(
        "architecture document, execution mapping, goal brief preview, and role evidence"
    )
    assert all(
        item.status == CoverageStatus.COVERED
        for item in packet.review_package.gate_b_checklist.goal_alignment
    )
    assert all(
        item.status == CoverageStatus.COVERED
        for item in packet.review_package.gate_b_checklist.requirement_coverage
    )
    assert "Architecture document ready for approval: yes" in markdown
    assert "Approved product modules: api, missions, tui" in markdown
    assert "Execution modules: api, missions, tui" in markdown
    assert "execution modules without explicit product mapping" not in markdown
    assert "approved product modules not yet covered by execution mapping" not in markdown


def test_gate_b_readiness_blocks_approval_when_integrator_has_blocking_items() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    product_document = service.get_product_document(mission_id)
    brief = service.get_brief(mission_id)
    option_memo = service.get_option_memo(mission_id)
    base_bundle = ArchitectureService().build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=option_memo.modules,
        product_document_ref=f"product_document:{mission_id}",
    )
    revised_cards = []
    for card in base_bundle.cards:
        if card.role == ArchitectureRole.ARCHITECTURE_INTEGRATOR:
            revised_cards.append(
                card.model_copy(
                    update={
                        "approval_verdict": ArchitectureApprovalVerdict.REVISE,
                        "blocking_items": ("repo-root docs are still implicit",),
                        "must_fix_before_freeze": (
                            "explicitly own README.md and USAGE.md inside the module boundary",
                        ),
                    }
                )
            )
        else:
            revised_cards.append(card)
    service._architecture_service = StubArchitectureBundleService(
        base_bundle.model_copy(update={"cards": tuple(revised_cards)})
    )

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)
    markdown = service.get_gate_markdown(mission_id, GateName.GATE_B)

    assert any(
        item.item == "architecture integrator approves the freeze with no blocking items"
        and item.status == DocumentationStatus.FAIL
        for item in packet.review_package.gate_b_checklist.documentation_check
    )
    assert "Architecture document ready for approval: no" in markdown
    with pytest.raises(
        MissionControlError,
        match="architecture integrator approves the freeze with no blocking items",
    ):
        service.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        )


def test_gate_b_readiness_accepts_textual_integrator_approval() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    product_document = service.get_product_document(mission_id)
    brief = service.get_brief(mission_id)
    option_memo = service.get_option_memo(mission_id)
    base_bundle = ArchitectureService().build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=option_memo.modules,
        product_document_ref=f"product_document:{mission_id}",
    )
    revised_cards = []
    for card in base_bundle.cards:
        if card.role == ArchitectureRole.ARCHITECTURE_INTEGRATOR:
            revised_cards.append(
                card.model_copy(
                    update={
                        "approval_verdict": None,
                        "blocking_items": (
                            "None. The revision comments are already satisfied.",
                        ),
                        "must_fix_before_freeze": (
                            "None. The freeze conditions are already met.",
                        ),
                        "summary": "Single-module app remains the frozen compatibility boundary.",
                        "recommendation": (
                            "Approve the frozen app slice as the smallest complete "
                            "compatibility change."
                        ),
                        "response_markdown": "Approved. No blocking items remain.",
                    }
                )
            )
        else:
            revised_cards.append(card)
    revised_bundle = base_bundle.model_copy(
        update={
            "cards": tuple(revised_cards),
            "architecture_document": base_bundle.architecture_document.model_copy(
                update={
                    "approval_recommendation": (
                        "Approve the frozen app slice as the smallest complete "
                        "compatibility change."
                    ),
                    "decision_rationale": (
                        f"{base_bundle.architecture_document.decision_rationale} "
                        "Approval recommendation: Approve the frozen app slice as the "
                        "smallest complete compatibility change. "
                        "Blocking items: None. The revision comments are already satisfied. "
                        "Must fix before freeze: None. The freeze conditions are already "
                        "met."
                    ).strip(),
                }
            ),
        }
    )
    service._architecture_service = StubArchitectureBundleService(revised_bundle)

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)
    markdown = service.get_gate_markdown(mission_id, GateName.GATE_B)

    assert any(
        item.item == "architecture integrator approves the freeze with no blocking items"
        and item.status == DocumentationStatus.PASS
        for item in packet.review_package.gate_b_checklist.documentation_check
    )
    assert "Architecture document ready for approval: yes" in markdown


def test_gate_a_markdown_uses_stage_aware_goal_brief_placeholders() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    markdown = service.get_gate_markdown(mission_id, GateName.GATE_A)
    audit_markdown = service.get_gate_markdown_audit(mission_id, GateName.GATE_A)

    assert "No approved product modules are available yet." not in markdown
    assert "No execution modules are available yet." not in markdown
    assert "No product-to-execution traceability is available yet." not in markdown
    assert "Product execution mapping ref: not generated yet" not in markdown
    assert "No approved product modules are available yet." in audit_markdown
    assert "No execution modules are available yet." in audit_markdown
    assert "No product-to-execution traceability is available yet." in audit_markdown
    assert "Product execution mapping ref: not generated yet" in audit_markdown


def test_gate_b_approval_succeeds_when_explicit_modules_override_matches_execution_scope() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build a user service",
        modules=("api", "missions", "tui"),
    )
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )

    mission = service.get_mission(mission_id)
    assert gate_b_record.mission_snapshot.phase == MissionPhase.COMPLETED
    assert mission.mission_snapshot.phase == MissionPhase.COMPLETED


def test_gate_b_markdown_is_generated_after_gate_a_approval() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    approved = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    markdown = service.get_gate_markdown(mission_id, GateName.GATE_B)

    assert approved.artifact_refs.gate_b_markdown_id is not None
    assert markdown.startswith("# Gate B Review - ")
    assert "## Product Document" in markdown
    assert "## Architecture Document" in markdown
    assert "### Review Synthesis" in markdown


def test_gate_b_approval_persists_planning_checkpoint_before_execution(tmp_path) -> None:
    service, _project_root, _workspace_root, state_root = (
        build_persistent_control_service_with_workspace(tmp_path)
    )
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    def _interrupt_execution(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("execution launch interrupted")

    service._workflow_service.execute_foundation = _interrupt_execution  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="execution launch interrupted"):
        service.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        )

    record = service.get_mission(mission_id)
    assert record.mission_snapshot.phase == MissionPhase.PLANNING
    assert record.artifact_refs.goal_brief_id == f"goal_brief:{mission_id}"
    assert record.artifact_refs.task_tree_id == f"{mission_id}:task_tree"
    assert record.artifact_refs.task_contract_ids

    state_payload = json.loads(
        (state_root / "missions" / mission_id / "state.json").read_text(encoding="utf-8")
    )
    persisted_refs = state_payload["record"]["artifact_refs"]
    assert persisted_refs["goal_brief_id"] == f"goal_brief:{mission_id}"
    assert persisted_refs["task_tree_id"] == f"{mission_id}:task_tree"
    assert persisted_refs["task_contract_ids"]


def test_create_mission_repo_grounds_generated_modules_to_existing_inventory(tmp_path) -> None:
    service, project_root, _workspace_root = build_control_service_with_workspace(tmp_path)
    for module_name in ("shell", "missions", "qa"):
        module_root = project_root / "src" / "codemesh" / module_name
        module_root.mkdir(parents=True)
        (module_root / "__init__.py").write_text("", encoding="utf-8")

    seeded_bundle = DecisionService().build_bundle("Improve shell mission QA flow")
    seeded_bundle = seeded_bundle.model_copy(
        update={
            "option_memo": seeded_bundle.option_memo.model_copy(
                update={"modules": ("shell_missions", "pytest_coverage")}
            ),
            "product_document": seeded_bundle.product_document.model_copy(
                update={"recommended_modules": ("shell_missions", "pytest_coverage")}
            ),
        }
    )
    service._decision_service = StubDecisionBundleService(seeded_bundle)

    record = service.create_mission("Improve shell mission QA flow")
    mission_id = record.mission_snapshot.mission_id
    memo = service.get_option_memo(mission_id)
    product_document = service.get_product_document(mission_id)
    brief = service.get_brief(mission_id)

    assert memo.modules == ("shell", "missions", "qa")
    assert product_document.recommended_modules == ("shell", "missions", "qa")
    assert (
        "Repo-grounded module selection: use only modules confirmed in the current "
        "codebase inventory." in brief.constraints
    )
    assert "Repo-grounded modules selected from the current codebase inventory" in memo.rationale


def test_create_mission_filters_internal_control_modules_out_of_product_scope(tmp_path) -> None:
    service, project_root, _workspace_root = build_control_service_with_workspace(tmp_path)
    for module_name in ("gates", "governance", "api", "missions", "shell", "observability"):
        module_root = project_root / "src" / "codemesh" / module_name
        module_root.mkdir(parents=True)
        (module_root / "__init__.py").write_text("", encoding="utf-8")

    raw_request = (
        "Enable operators to see authoritative completion and approval status across api, "
        "missions, shell, and observability without manual polling."
    )
    seeded_bundle = DecisionService().build_bundle(raw_request)
    seeded_bundle = seeded_bundle.model_copy(
        update={
            "option_memo": seeded_bundle.option_memo.model_copy(
                update={
                    "modules": (
                        "gates",
                        "governance",
                        "api",
                        "missions",
                        "shell",
                        "observability",
                    )
                }
            ),
            "product_document": seeded_bundle.product_document.model_copy(
                update={
                    "recommended_modules": (
                        "gates",
                        "governance",
                        "api",
                        "missions",
                        "shell",
                        "observability",
                    )
                }
            ),
        }
    )
    service._decision_service = StubDecisionBundleService(seeded_bundle)

    record = service.create_mission(raw_request)
    mission_id = record.mission_snapshot.mission_id
    memo = service.get_option_memo(mission_id)
    product_document = service.get_product_document(mission_id)
    brief = service.get_brief(mission_id)

    assert memo.modules == ("api", "missions", "shell", "observability")
    assert product_document.recommended_modules == (
        "api",
        "missions",
        "shell",
        "observability",
    )
    assert (
        "Repo-grounded product scope selection: defer internal or non-surface modules "
        "until architecture proves explicit product traceability." in brief.constraints
    )
    assert all("repo_grounded_" not in item for item in brief.constraints)
    assert (
        "Deferred non-surface or internal modules until architecture proves explicit "
        "product traceability" in memo.rationale
    )


def test_create_mission_drops_non_inventory_scope_labels_from_product_modules(tmp_path) -> None:
    service, project_root, _workspace_root = build_control_service_with_workspace(tmp_path)
    for module_name in ("api", "missions", "shell", "observability"):
        module_root = project_root / "src" / "codemesh" / module_name
        module_root.mkdir(parents=True)
        (module_root / "__init__.py").write_text("", encoding="utf-8")

    raw_request = (
        "给 CodeMesh 增加显式的完成/审批 hook 信号，让 api、missions、shell、"
        "observability 都能看到一致终止状态。"
    )
    seeded_bundle = DecisionService().build_bundle(raw_request)
    seeded_bundle = seeded_bundle.model_copy(
        update={
            "option_memo": seeded_bundle.option_memo.model_copy(
                update={
                    "modules": (
                        "completion_termination_semantics",
                        "observability",
                        "api",
                        "missions",
                        "shell",
                        "minimal_termination_query",
                        "termination_validation_examples",
                    )
                }
            ),
            "product_document": seeded_bundle.product_document.model_copy(
                update={
                    "recommended_modules": (
                        "completion_termination_semantics",
                        "observability",
                        "api",
                        "missions",
                        "shell",
                        "minimal_termination_query",
                        "termination_validation_examples",
                    )
                }
            ),
        }
    )
    service._decision_service = StubDecisionBundleService(seeded_bundle)

    record = service.create_mission(raw_request)
    mission_id = record.mission_snapshot.mission_id
    memo = service.get_option_memo(mission_id)
    product_document = service.get_product_document(mission_id)

    assert memo.modules == ("observability", "api", "missions", "shell")
    assert product_document.recommended_modules == (
        "observability",
        "api",
        "missions",
        "shell",
    )
    assert "completion_termination_semantics" in memo.rationale
    assert "minimal_termination_query" in memo.rationale


def test_create_mission_keeps_internal_modules_when_request_explicitly_names_them(tmp_path) -> None:
    service, project_root, _workspace_root = build_control_service_with_workspace(tmp_path)
    for module_name in ("gates", "governance", "api"):
        module_root = project_root / "src" / "codemesh" / module_name
        module_root.mkdir(parents=True)
        (module_root / "__init__.py").write_text("", encoding="utf-8")

    raw_request = "Tighten gates and governance approval workflow across api surfaces."
    seeded_bundle = DecisionService().build_bundle(raw_request)
    seeded_bundle = seeded_bundle.model_copy(
        update={
            "option_memo": seeded_bundle.option_memo.model_copy(
                update={"modules": ("gates", "governance", "api")}
            ),
            "product_document": seeded_bundle.product_document.model_copy(
                update={"recommended_modules": ("gates", "governance", "api")}
            ),
        }
    )
    service._decision_service = StubDecisionBundleService(seeded_bundle)

    record = service.create_mission(raw_request)
    mission_id = record.mission_snapshot.mission_id
    memo = service.get_option_memo(mission_id)
    product_document = service.get_product_document(mission_id)

    assert record.mission_snapshot.current_gate == GateName.GATE_A
    assert memo.modules == ("gates", "governance", "api")
    assert product_document.recommended_modules == ("gates", "governance", "api")


def test_gate_b_checklist_collects_architecture_risks() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)
    checklist = packet.review_package.gate_b_checklist
    risks = {item.risk for item in checklist.risk_assessment}

    assert "shared abstractions introduced too early will destroy isolation" in risks


def test_gate_b_checklist_dedupes_repeat_risks_and_excludes_constraints() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_B)
    risks = tuple(item.risk for item in packet.review_package.gate_b_checklist.risk_assessment)
    goal_brief_preview = packet.review_package.goal_brief_preview

    assert risks.count("scope drift") == 1
    assert "package_by_business" not in risks
    assert "package_by_business" not in goal_brief_preview.risk_boundaries
    assert (
        "Modules consume approved artifacts and task contracts, not peer chat context."
        not in goal_brief_preview.risk_boundaries
    )


def test_control_service_exposes_gate_c_packet_when_governance_review_is_pending() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_C)
    execution_report_count = len(service.get_execution_reports(mission_id))

    assert packet.gate == GateName.GATE_C
    assert packet.status.value == "waiting"
    assert packet.allowed_actions == (GateAction.APPROVE, GateAction.REJECT)
    assert packet.review_package.goal_brief.goal == "Build a user service"
    assert packet.review_package.brief.goal == "Build a user service"
    assert packet.review_package.acceptance.accepted is True
    assert len(packet.review_package.proposals) == 1
    assert len(packet.review_package.failure_registry) == execution_report_count
    assert packet.review_package.governance.proposals[0].status == ProposalStatus.PENDING
    assert packet.review_package.failure_registry[0].artifact_refs

    markdown = service.get_gate_markdown(mission_id, GateName.GATE_C)

    assert markdown.startswith("# Gate C Review - ")
    assert "## Goal Brief" in markdown
    assert "## Current Conclusion" in markdown
    assert "## Evidence" in markdown
    assert "## Consequences" in markdown


def test_control_service_exposes_task_and_report_artifacts() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")
    mission_id = record.mission_snapshot.mission_id

    artifact_refs = service.get_artifact_refs(mission_id)
    task_tree = service.get_task_tree(mission_id)
    task_contracts = service.get_task_contracts(mission_id)
    execution_reports = service.get_execution_reports(mission_id)
    qa_reports = service.get_qa_reports(mission_id)
    branch_reports = service.get_branch_acceptance_reports(mission_id)
    repository_report = service.get_repository_qa_report(mission_id)
    module_count = len(service.get_option_memo(mission_id).modules)

    assert artifact_refs.task_tree_id.endswith(":task_tree")
    assert artifact_refs.repository_qa_report_id is not None
    assert len(task_tree.nodes) >= 1
    assert len(task_contracts) == module_count * 3
    assert len(execution_reports) == module_count * 3
    assert len(qa_reports) == module_count * 3
    assert len(branch_reports) == module_count
    assert repository_report.status.value == "pass"
    assert all(report.status.value == "succeeded" for report in execution_reports)
    assert all(report.status.value == "pass" for report in qa_reports)
    assert all(report.status.value == "pass" for report in branch_reports)


def test_gate_a_approval_emits_richer_execution_and_repository_events() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    timeline = service.get_timeline(mission_id)
    execution_event = next(
        event for event in timeline if event.event_type == "task:execution_completed"
    )
    repository_event = next(
        event for event in timeline if event.event_type == "repository:qa_verdict"
    )

    assert execution_event.payload["changed_file_count"] >= 0
    assert execution_event.payload["unresolved_risk_count"] == 0
    assert "retry_directive" in execution_event.payload
    assert execution_event.payload["artifact_id"].endswith(
        f":execution_report:{execution_event.payload['task_id']}"
    )
    assert execution_event.payload["executor_failure_kind"] is None
    assert execution_event.payload["_event_context"]["entity"] == "task"
    assert execution_event.payload["_event_context"]["verb"] == "execution_completed"
    assert execution_event.payload["_event_context"]["status"] == "succeeded"
    assert (
        execution_event.payload["_event_context"]["task_id"]
        == execution_event.payload["task_id"]
    )
    assert repository_event.payload["artifact_id"].endswith(":repository_qa_report")
    assert repository_event.payload["failed_checks"] == ()
    assert repository_event.payload["_event_context"]["entity"] == "repository"
    assert repository_event.payload["_event_context"]["verb"] == "qa_verdict"
    assert repository_event.payload["_event_context"]["status"] == "pass"


def test_gate_a_approval_emits_workspace_lifecycle_events_when_workspace_protocol_enabled(
    tmp_path,
) -> None:
    artifact_store = ArtifactStore()
    mission_service = MissionService()
    decision_service = DecisionService()
    planning_service = PlanningService()
    governance_service = GovernanceService()
    qa_service = QAService()
    project_root = tmp_path / "project"
    project_root.mkdir()
    workspace_root = tmp_path / "state" / "workspaces"
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=tmp_path / "state" / "patches",
    )
    service = MissionControlService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        workflow_service=workflow_service,
        governance_service=governance_service,
        qa_service=qa_service,
        default_executor=StubExecutor(),
        workspace_root=workspace_root,
    )
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    timeline = service.get_timeline(mission_id)
    workspace_event = next(
        event for event in timeline if event.event_type == "workspace:lifecycle"
    )

    assert workspace_event.payload["task_id"].endswith("-T1")
    assert workspace_event.payload["workspace_exists"] is False
    assert workspace_event.payload["mergeable"] is False
    assert workspace_event.payload["finalized_reason"] == "cleanup_completed"
    assert workspace_event.payload["merge_block_reason"] is None
    assert workspace_event.payload["_event_context"]["entity"] == "workspace"
    assert workspace_event.payload["_event_context"]["verb"] == "lifecycle"
    assert workspace_event.payload["_event_context"]["status"] == "cleaned"


def test_record_task_intervention_abort_branch_propagates_and_reopens_gate_b() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    class _SelectiveExecutor:
        def execute(self, request) -> ExecutionReport:
            if request.task_id.endswith("T2"):
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.BLOCKED,
                    summary=f"{request.task_id} blocked for manual decision",
                    tests_run=request.contract.tests,
                    decisions=("requires product decision for branch scope",),
                    retry_directive=RetryDirective.ESCALATE,
                    blocked_reason="manual product decision required",
                )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"{request.task_id} completed",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("baseline execution completed",),
            )

    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=_SelectiveExecutor(),
    )
    assert gate_a_record.mission_snapshot.phase == MissionPhase.GATE_B_PENDING
    assert gate_b_record.mission_snapshot.phase == MissionPhase.EXECUTING
    assert gate_b_record.mission_snapshot.current_gate is None

    blocked_report = next(
        report
        for report in service.get_execution_reports(mission_id)
        if report.status == ExecutionStatus.BLOCKED
    )
    intervention_payload = service.record_task_intervention(
        mission_id,
        blocked_report.task_id,
        action="abort_branch",
        guidance="这一条分支先终止，后续版本再补",
        decided_by="human_reviewer",
    )

    assert intervention_payload["action"] == "abort_branch"
    assert intervention_payload["branch_task_id"] is not None
    assert blocked_report.task_id in intervention_payload["waived_task_ids"]
    assert intervention_payload["ready_for_gate_b"] is True
    assert intervention_payload["gate_b_opened"] is True
    updated = service.get_mission(mission_id)
    assert updated.mission_snapshot.phase == MissionPhase.GOVERNING
    assert updated.mission_snapshot.current_gate == GateName.GATE_C
    assert updated.acceptance_summary.accepted is True
    assert len(updated.task_interventions) == 1
    assert updated.task_interventions[0].action == "abort_branch"
    assert blocked_report.task_id in updated.task_interventions[0].waived_task_ids
    timeline_event_types = {event.event_type for event in service.get_timeline(mission_id)}
    assert "task:intervened" in timeline_event_types
    assert "branch:aborted" in timeline_event_types


def test_record_task_intervention_skip_records_waiver_without_branch_abort() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )
    assert gate_a_record.mission_snapshot.phase == MissionPhase.GATE_B_PENDING
    assert gate_b_record.mission_snapshot.phase == MissionPhase.EXECUTING

    first_report = service.get_execution_reports(mission_id)[0]
    intervention_payload = service.record_task_intervention(
        mission_id,
        first_report.task_id,
        action="skip",
        guidance="先跳过这个任务",
    )

    assert intervention_payload["action"] == "skip"
    assert intervention_payload["branch_task_id"] is not None
    assert intervention_payload["waived_task_ids"] == (first_report.task_id,)
    assert intervention_payload["blocked_task_ids"] == ()
    updated = service.get_mission(mission_id)
    assert len(updated.task_interventions) == 1
    assert updated.task_interventions[0].action == "skip"
    assert updated.task_interventions[0].task_id == first_report.task_id
    assert updated.mission_snapshot.phase == MissionPhase.EXECUTING


def test_record_task_intervention_retry_with_guidance_records_machine_retry_note() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )
    first_report = service.get_execution_reports(mission_id)[0]

    intervention_payload = service.record_task_intervention(
        mission_id,
        first_report.task_id,
        action="retry_with_guidance",
        guidance="tighten scope and rerun the task",
    )

    assert intervention_payload["action"] == "retry_with_guidance"
    assert intervention_payload["branch_task_id"] is not None
    assert intervention_payload["waived_task_ids"] == ()
    assert intervention_payload["blocked_task_ids"] == ()
    updated = service.get_mission(mission_id)
    assert len(updated.task_interventions) == 1
    assert updated.task_interventions[0].action == "retry_with_guidance"
    assert updated.task_interventions[0].guidance == "tighten scope and rerun the task"
    assert updated.mission_snapshot.phase == MissionPhase.EXECUTING


def test_abort_branch_intervention_is_reflected_in_acceptance_notes() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    class _SelectiveExecutor:
        def execute(self, request) -> ExecutionReport:
            if request.task_id.endswith("T2"):
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.BLOCKED,
                    summary=f"{request.task_id} blocked for manual decision",
                    tests_run=request.contract.tests,
                    decisions=("requires product decision for branch scope",),
                    retry_directive=RetryDirective.ESCALATE,
                    blocked_reason="manual product decision required",
                )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"{request.task_id} completed",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("baseline execution completed",),
            )

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=_SelectiveExecutor(),
    )
    blocked_report = next(
        report
        for report in service.get_execution_reports(mission_id)
        if report.status == ExecutionStatus.BLOCKED
    )
    service.record_task_intervention(
        mission_id,
        blocked_report.task_id,
        action="abort_branch",
        guidance="先终止这个分支",
    )

    acceptance = service.get_acceptance(mission_id)
    assert any("abort_branch" in note for note in acceptance.notes)


def test_gate_b_execution_records_automatic_module_send_back_interventions() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    class _SelectiveExecutor:
        def execute(self, request) -> ExecutionReport:
            if request.task_id.endswith("T2"):
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.BLOCKED,
                    summary=f"{request.task_id} blocked for branch review",
                    tests_run=request.contract.tests,
                    decisions=("branch review requested send-back",),
                    retry_directive=RetryDirective.ESCALATE,
                    blocked_reason="branch acceptance needs another iteration",
                )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"{request.task_id} completed",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("baseline execution completed",),
            )

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=_SelectiveExecutor(),
    )

    automatic_interventions = [
        intervention
        for intervention in gate_b_record.task_interventions
        if intervention.decided_by == "module_delivery_lead"
    ]

    assert gate_b_record.mission_snapshot.phase == MissionPhase.EXECUTING
    assert automatic_interventions
    assert automatic_interventions[0].action == "retry_with_guidance"
    assert automatic_interventions[0].branch_task_id is not None
    assert automatic_interventions[0].guidance
    assert any(
        note.startswith("automatic send-back:")
        for note in gate_b_record.acceptance_summary.notes
    )
    automatic_failures = tuple(
        failure
        for failure in gate_b_record.governance_summary.failures
        if failure.source.startswith("module_send_back:")
    )
    assert automatic_failures
    assert automatic_failures[0].retry_directive == "retry_with_guidance"
    assert automatic_failures[0].artifact_refs
    assert automatic_failures[0].unresolved_risks
    failure_registry = service.get_failure_registry(mission_id)
    assert any(
        entry["source"].startswith("module_send_back:")
        and entry["retry_directive"] == "retry_with_guidance"
        for entry in failure_registry
    )
    gate_c_markdown = service.get_gate_markdown(mission_id, GateName.GATE_C)
    assert "Gate C open: no" in gate_c_markdown
    assert "Gate C has not been opened yet" in gate_c_markdown
    timeline_event_types = {event.event_type for event in service.get_timeline(mission_id)}
    assert "module:sent_back" in timeline_event_types


def test_upward_review_chain_passes_for_completed_mission() -> None:
    service = build_control_service()

    record = service.create_and_run("Build a user service")
    chain = service.get_upward_review_chain(record.mission_snapshot.mission_id)

    assert chain.overall_status == ReviewStatus.PASS
    assert tuple(layer.layer_id for layer in chain.layers) == ("L4", "L3", "L2")
    assert all(layer.status == ReviewStatus.PASS for layer in chain.layers)


def test_upward_review_chain_reflects_module_send_back() -> None:
    service = build_control_service()
    created = service.create_mission(
        "Build user records",
        plan_template=PlanTemplate.BACKEND_CRUD,
    )
    mission_id = created.mission_snapshot.mission_id

    class _SelectiveExecutor:
        def execute(self, request) -> ExecutionReport:
            if request.task_id.endswith("T2"):
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.BLOCKED,
                    summary=f"{request.task_id} blocked for branch review",
                    tests_run=request.contract.tests,
                    decisions=("branch review requested send-back",),
                    retry_directive=RetryDirective.ESCALATE,
                    blocked_reason="branch acceptance needs another iteration",
                )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"{request.task_id} completed",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("baseline execution completed",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        executor=_SelectiveExecutor(),
    )

    chain = service.get_upward_review_chain(mission_id)
    gate_c_packet = service.get_gate_packet(mission_id, GateName.GATE_C)

    assert chain.overall_status == ReviewStatus.BLOCKED
    assert chain.layers[0].layer_id == "L4"
    assert chain.layers[0].status == ReviewStatus.BLOCKED
    assert chain.layers[1].status == ReviewStatus.BLOCKED
    assert chain.layers[2].status == ReviewStatus.BLOCKED
    assert gate_c_packet.review_package.upward_review_chain is not None
    assert gate_c_packet.review_package.upward_review_chain.overall_status == ReviewStatus.BLOCKED
    gate_c_markdown = service.get_gate_markdown(mission_id, GateName.GATE_C)
    assert "## Upward Review Chain" in gate_c_markdown
    assert "L4 Planning/Contract Layer [verification] -> blocked" in gate_c_markdown


def test_get_missing_mission_raises_not_found() -> None:
    service = build_control_service()

    with pytest.raises(MissionNotFoundError):
        service.get_mission("mission-missing")


def test_create_and_run_rejects_blank_request() -> None:
    service = build_control_service()

    with pytest.raises(MissionControlError):
        service.create_and_run("   ")
