from __future__ import annotations

from codemesh.app import build_runtime
from codemesh.gates import GateAction, GateDecision, GateName


def test_runtime_restores_persisted_mission_state(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"

    runtime = build_runtime(state_root=state_root)
    created = runtime.mission_control_service.create_and_run("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    reloaded_runtime = build_runtime(state_root=state_root)
    restored = reloaded_runtime.mission_control_service.get_mission(mission_id)
    restored_brief = reloaded_runtime.mission_control_service.get_brief(mission_id)
    restored_timeline = reloaded_runtime.mission_control_service.get_timeline(mission_id)
    restored_operations = reloaded_runtime.mission_control_service.get_operations(mission_id)
    restored_operations_summary = reloaded_runtime.mission_control_service.get_operations_summary(
        mission_id
    )

    assert restored.mission_snapshot.mission_id == mission_id
    assert restored.mission_snapshot.phase == created.mission_snapshot.phase
    assert restored.acceptance_summary.accepted is True
    assert restored_brief.goal == "Build a user service"
    assert len(restored_timeline) >= 1
    assert len(restored_operations) >= 1
    assert restored_operations[0].mission_id == mission_id
    assert restored_operations_summary.total_count == len(restored_operations)


def test_runtime_list_missions_reads_persisted_records(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"

    runtime = build_runtime(state_root=state_root)
    created = runtime.mission_control_service.create_mission("Build a user service")

    reloaded_runtime = build_runtime(state_root=state_root)
    records = reloaded_runtime.mission_control_service.list_missions()

    assert len(records) == 1
    assert records[0].mission_snapshot.mission_id == created.mission_snapshot.mission_id
    assert records[0].mission_snapshot.current_gate is not None


def test_runtime_restores_persisted_planning_modules(tmp_path) -> None:
    state_root = tmp_path / "codemesh-state"

    runtime = build_runtime(state_root=state_root)
    created = runtime.mission_control_service.create_mission("Build a user service", module="qa")
    mission_id = created.mission_snapshot.mission_id

    reloaded_runtime = build_runtime(state_root=state_root)
    restored = reloaded_runtime.mission_control_service.get_mission(mission_id)
    gate_a_record = reloaded_runtime.mission_control_service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert restored.planning_modules == ("qa",)
    assert gate_a_record.mission_snapshot.current_gate == GateName.GATE_B
    assert tuple(
        contract.module
        for contract in reloaded_runtime.mission_control_service.get_task_contracts(mission_id)
    ) == ("qa", "qa")
