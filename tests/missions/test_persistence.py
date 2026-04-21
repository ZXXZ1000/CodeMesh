from __future__ import annotations

import pytest

from codemesh.app import build_runtime
from codemesh.execution import StubExecutor
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionPhase
from codemesh.planning import PlanTemplate


def test_runtime_restores_persisted_mission_state(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

    runtime = build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor=StubExecutor(),
    )
    created = runtime.mission_control_service.create_and_run("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    reloaded_runtime = build_runtime(project_root=project_root, state_root=state_root)
    restored = reloaded_runtime.mission_control_service.get_mission(mission_id)
    restored_brief = reloaded_runtime.mission_control_service.get_brief(mission_id)
    restored_markdown = reloaded_runtime.mission_control_service.get_gate_markdown(
        mission_id,
        GateName.GATE_A,
    )
    restored_timeline = reloaded_runtime.mission_control_service.get_timeline(mission_id)
    restored_operations = reloaded_runtime.mission_control_service.get_operations(mission_id)
    restored_operations_summary = reloaded_runtime.mission_control_service.get_operations_summary(
        mission_id
    )
    docs_dir = state_root / "missions" / mission_id / "docs"
    markdown_docs = sorted(docs_dir.glob("gate_a_review_markdown*.md"))

    assert restored.mission_snapshot.mission_id == mission_id
    assert restored.mission_snapshot.phase == created.mission_snapshot.phase
    assert restored.acceptance_summary.accepted == created.acceptance_summary.accepted
    assert restored_brief.goal == "Build a user service"
    assert restored_markdown.startswith("# Gate A Review - ")
    assert markdown_docs
    assert markdown_docs[-1].read_text(encoding="utf-8").startswith("# Gate A Review - ")
    assert len(restored_timeline) >= 1
    assert len(restored_operations) >= 1
    assert restored_operations[0].mission_id == mission_id
    assert restored_operations_summary.total_count == len(restored_operations)


def test_runtime_list_missions_reads_persisted_records(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

    runtime = build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor=StubExecutor(),
    )
    created = runtime.mission_control_service.create_mission("Build a user service")

    reloaded_runtime = build_runtime(project_root=project_root, state_root=state_root)
    records = reloaded_runtime.mission_control_service.list_missions()

    assert len(records) == 1
    assert records[0].mission_snapshot.mission_id == created.mission_snapshot.mission_id
    assert records[0].mission_snapshot.current_gate is not None


def test_runtime_restores_persisted_planning_modules(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

    runtime = build_runtime(project_root=project_root, state_root=state_root)
    created = runtime.mission_control_service.create_mission("Build a user service", module="qa")
    mission_id = created.mission_snapshot.mission_id

    reloaded_runtime = build_runtime(project_root=project_root, state_root=state_root)
    restored = reloaded_runtime.mission_control_service.get_mission(mission_id)
    gate_a_record = reloaded_runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    gate_b_record = reloaded_runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )

    assert restored.planning_modules == ("qa",)
    assert gate_a_record.mission_snapshot.phase == MissionPhase.GATE_B_PENDING
    assert gate_a_record.mission_snapshot.current_gate == GateName.GATE_B
    assert gate_b_record.mission_snapshot.phase in {
        MissionPhase.COMPLETED,
        MissionPhase.EXECUTING,
        MissionPhase.GOVERNING,
    }
    assert gate_b_record.mission_snapshot.current_gate in {None, GateName.GATE_B, GateName.GATE_C}
    assert all(
        contract.module == "qa"
        for contract in reloaded_runtime.mission_control_service.get_task_contracts(mission_id)
    )


@pytest.mark.parametrize(
    ("raw_template", "expected_template"),
    (
        ("backend_crud", PlanTemplate.BACKEND_CRUD),
        ("contract_freeze", PlanTemplate.CONTRACT_FREEZE),
    ),
)
def test_runtime_restores_persisted_planning_template(
    tmp_path,
    raw_template: str,
    expected_template: PlanTemplate,
) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

    runtime = build_runtime(project_root=project_root, state_root=state_root)
    created = runtime.mission_control_service.create_mission(
        "Build a user service",
        plan_template=raw_template,
    )
    mission_id = created.mission_snapshot.mission_id

    reloaded_runtime = build_runtime(project_root=project_root, state_root=state_root)
    restored = reloaded_runtime.mission_control_service.get_mission(mission_id)
    gate_a_record = reloaded_runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert restored.planning_template == expected_template
    assert gate_a_record.planning_template == expected_template
    assert all(
        contract.plan_template == expected_template
        for contract in reloaded_runtime.mission_control_service.get_task_contracts(mission_id)
    )


def test_delete_mission_removes_persisted_state_file(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"
    project_root = tmp_path / "project"
    project_root.mkdir()

    runtime = build_runtime(project_root=project_root, state_root=state_root)
    created = runtime.mission_control_service.create_and_run("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    state_path = state_root / "missions" / mission_id / "state.json"
    assert state_path.exists() is True

    runtime.mission_control_service.delete_mission(mission_id)
    reloaded_runtime = build_runtime(project_root=project_root, state_root=state_root)

    assert state_path.exists() is False
    assert reloaded_runtime.mission_control_service.list_missions() == ()
