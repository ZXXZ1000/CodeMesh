import pytest

from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionPhase, MissionService, MissionStatus, MissionTransitionError


def test_create_mission_starts_in_understanding_phase() -> None:
    service = MissionService()

    mission = service.create_mission("Build a user service")

    assert mission.mission_id.startswith("mission-")
    assert mission.phase == MissionPhase.UNDERSTANDING
    assert mission.status == MissionStatus.ACTIVE


def test_gate_a_approve_moves_mission_into_planning() -> None:
    service = MissionService()
    mission = service.create_mission("Build a user service")
    mission = service.open_gate(service.start_deciding(mission), GateName.GATE_A)

    updated = service.apply_gate_decision(
        mission,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )

    assert updated.phase == MissionPhase.PLANNING
    assert updated.current_gate is None
    assert len(updated.gate_history) == 1


def test_gate_b_revise_sends_mission_back_to_execution() -> None:
    service = MissionService()
    mission = service.create_mission("Build a user service")
    mission = service.start_execution(
        service.start_planning(service.open_gate(service.start_deciding(mission), GateName.GATE_A))
    )
    mission = service.mark_delivery_ready(mission)

    revised = service.apply_gate_decision(
        mission,
        GateDecision(
            gate=GateName.GATE_B,
            action=GateAction.REVISE,
            comments="Split the API module before retry.",
        ),
    )

    assert revised.phase == MissionPhase.EXECUTING
    assert revised.status == MissionStatus.ACTIVE


def test_attach_artifact_deduplicates_ids() -> None:
    service = MissionService()
    mission = service.create_mission("Build a user service")

    mission = service.attach_artifact(mission, "mission_brief:1")
    mission = service.attach_artifact(mission, "mission_brief:1")

    assert mission.artifact_ids == ("mission_brief:1",)


def test_apply_gate_decision_requires_matching_open_gate() -> None:
    service = MissionService()
    mission = service.create_mission("Build a user service")

    with pytest.raises(MissionTransitionError):
        service.apply_gate_decision(
            mission,
            GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
        )
