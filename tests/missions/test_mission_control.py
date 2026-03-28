from __future__ import annotations

import json

import pytest

from codemesh.artifacts import ArtifactStore
from codemesh.decision import DecisionService
from codemesh.execution import (
    ExecutionService,
    ExecutionStatus,
    RetryDirective,
    StubExecutor,
    WorkspaceLifecycleStatus,
    mark_task_workspace,
)
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.governance import GovernanceService, ProposalStatus
from codemesh.missions import (
    MissionControlError,
    MissionControlService,
    MissionNotFoundError,
    MissionPhase,
    MissionService,
    MissionStatus,
    MissionTransitionError,
    MissionWorkflowService,
)
from codemesh.planning import PlanningService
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
    )


def test_create_and_run_registers_completed_mission() -> None:
    service = build_control_service()

    record = service.create_and_run("Build a user service")
    module_count = len(service.get_option_memo(record.mission_snapshot.mission_id).modules)

    assert record.mission_snapshot.status == MissionStatus.COMPLETED
    assert record.acceptance_summary.accepted is True
    assert record.artifact_refs.mission_brief_id.startswith("mission_brief:")
    assert len(record.artifact_refs.execution_report_ids) == module_count * 2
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


def test_create_mission_stops_at_gate_a_pending() -> None:
    service = build_control_service()

    record = service.create_mission("Build a user service")

    assert record.mission_snapshot.phase == MissionPhase.GATE_A_PENDING
    assert record.mission_snapshot.current_gate == GateName.GATE_A
    assert record.acceptance_summary.accepted is False
    assert record.artifact_refs.task_tree_id is None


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
    assert payload["retry_safe"] is False
    assert payload["cleanup_safe"] is False
    assert payload["recommended_action"] == "inspect_workspaces"
    assert payload["recovery_hint"] == (
        "workspace lifecycle is unknown; inspect metadata before taking action"
    )
    assert payload["metadata"]["workspace_state"] == "active"
    assert payload["metadata"]["workspace_mode"] == "copy"
    assert payload["metadata"]["recovery_action"] == "none"
    assert payload["metadata"]["openable"] is True
    assert payload["metadata"]["retry_safe"] is False
    assert payload["metadata"]["cleanup_safe"] is False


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
    initial_memo_id = created.artifact_refs.option_memo_id

    first = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="First revise: add QA visibility.",
        ),
    )
    first_brief_id = first.artifact_refs.mission_brief_id
    first_memo_id = first.artifact_refs.option_memo_id

    second = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Second revise: prioritize governance policies.",
        ),
    )
    second_brief_id = second.artifact_refs.mission_brief_id
    second_memo_id = second.artifact_refs.option_memo_id
    second_memo = service.get_option_memo(mission_id)
    timeline = service.get_timeline(mission_id)

    assert first_brief_id != initial_brief_id
    assert first_memo_id != initial_memo_id
    assert second_brief_id != first_brief_id
    assert second_memo_id != first_memo_id
    assert second_brief_id.endswith(":rev:2")
    assert second_memo_id.endswith(":rev:2")
    assert "Second revise: prioritize governance policies." in second_memo.rationale
    assert "First revise: add QA visibility." in second_memo.rationale
    assert (
        second_memo.rationale.index("Second revise: prioritize governance policies.")
        < second_memo.rationale.index("First revise: add QA visibility.")
    )
    assert initial_brief_id in second.mission_snapshot.artifact_ids
    assert second_brief_id in second.mission_snapshot.artifact_ids
    reconverged_events = [event for event in timeline if event.event_type == "decision:reconverged"]
    assert len(reconverged_events) == 2
    assert reconverged_events[-1].payload["revision_iteration"] == 2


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


def test_module_override_persists_from_create_to_gate_a_execution() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service", module="qa")
    mission_id = created.mission_snapshot.mission_id
    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert created.planning_modules == ("qa",)
    assert gate_a_record.mission_snapshot.current_gate == GateName.GATE_B
    assert tuple(
        contract.module for contract in service.get_task_contracts(mission_id)
    ) == ("qa", "qa")
    assert len(service.get_branch_acceptance_reports(mission_id)) == 1


def test_modules_override_persists_from_create_to_gate_a_execution() -> None:
    service = build_control_service()

    created = service.create_mission("Build a user service", modules=("app", "api"))
    mission_id = created.mission_snapshot.mission_id
    gate_a_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert created.planning_modules == ("app", "api")
    assert gate_a_record.planning_modules == ("app", "api")
    assert tuple(contract.module for contract in service.get_task_contracts(mission_id)) == (
        "app",
        "app",
        "api",
        "api",
    )
    assert len(service.get_branch_acceptance_reports(mission_id)) == 2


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
    assert gate_a_record.acceptance_summary.accepted is True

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
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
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
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )
    gate_b_record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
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
    assert packet.decision_history == ()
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
    module_count = len(service.get_option_memo(mission_id).modules)

    assert packet.gate == GateName.GATE_B
    assert packet.status.value == "waiting"
    assert packet.last_decision is None
    assert packet.decision_history == ()
    assert packet.review_package.task_tree is not None
    assert len(packet.review_package.execution_reports) == module_count * 2
    assert len(packet.review_package.qa_reports) == module_count * 2
    assert len(packet.review_package.branch_acceptance_reports) == module_count
    assert packet.review_package.repository_qa_report is not None
    assert packet.review_package.acceptance.accepted is True


def test_control_service_exposes_gate_c_packet_when_governance_review_is_pending() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )
    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )

    packet = service.get_gate_packet(mission_id, GateName.GATE_C)
    execution_report_count = len(service.get_execution_reports(mission_id))

    assert packet.gate == GateName.GATE_C
    assert packet.status.value == "waiting"
    assert packet.allowed_actions == (GateAction.APPROVE, GateAction.REJECT)
    assert len(packet.review_package.proposals) == 1
    assert len(packet.review_package.failure_registry) == execution_report_count
    assert packet.review_package.governance.proposals[0].status == ProposalStatus.PENDING
    assert packet.review_package.failure_registry[0].artifact_refs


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
    assert len(task_contracts) == module_count * 2
    assert len(execution_reports) == module_count * 2
    assert len(qa_reports) == module_count * 2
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
        workspace_root=workspace_root,
    )
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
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


def test_get_missing_mission_raises_not_found() -> None:
    service = build_control_service()

    with pytest.raises(MissionNotFoundError):
        service.get_mission("mission-missing")


def test_create_and_run_rejects_blank_request() -> None:
    service = build_control_service()

    with pytest.raises(MissionControlError):
        service.create_and_run("   ")
