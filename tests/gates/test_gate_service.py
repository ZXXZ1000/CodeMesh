from __future__ import annotations

import pytest

from codemesh.decision import MissionBrief
from codemesh.gates import (
    GateAction,
    GateCReviewPackage,
    GateDecision,
    GateName,
    GateService,
    GateSnapshot,
    GateStatus,
)
from codemesh.governance import GovernanceSummary
from codemesh.qa import AcceptanceSummary


def test_open_gate_moves_snapshot_to_waiting() -> None:
    service = GateService()
    gate = GateSnapshot(gate=GateName.GATE_A, status=GateStatus.IDLE)

    opened = service.open_gate(gate)

    assert opened.status == GateStatus.WAITING


def test_decide_sets_gate_to_decided() -> None:
    service = GateService()
    gate = GateSnapshot(gate=GateName.GATE_B, status=GateStatus.WAITING)

    decided = service.decide(
        gate,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )

    assert decided.status == GateStatus.DECIDED
    assert decided.last_decision is not None


def test_decide_rejects_mismatched_gate() -> None:
    service = GateService()
    gate = GateSnapshot(gate=GateName.GATE_A, status=GateStatus.WAITING)

    with pytest.raises(ValueError):
        service.decide(
            gate,
            GateDecision(gate=GateName.GATE_B, action=GateAction.REJECT),
        )


def test_build_packet_preserves_traceability_and_allowed_actions() -> None:
    service = GateService()
    decision = GateDecision(gate=GateName.GATE_C, action=GateAction.APPROVE)
    brief = MissionBrief(
        goal="Build a user service",
        acceptance_criteria=("it passes tests",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    snapshot = service.snapshot_for_mission(
        gate=GateName.GATE_C,
        current_gate=GateName.GATE_C,
        gate_history=(decision,),
    )

    packet = service.build_packet(
        mission_id="mission-001",
        current_phase="governing",
        current_gate=GateName.GATE_C,
        gate_snapshot=snapshot,
        summary="governance proposals are ready",
        artifact_refs={"mission_brief_id": "mission_brief:mission-001"},
        decision_history=(decision,),
        review_package=GateCReviewPackage(
            goal_brief=brief.as_goal_brief(),
            brief=brief,
            acceptance=AcceptanceSummary(accepted=False),
            governance=GovernanceSummary(),
        ),
    )

    assert packet.allowed_actions == (GateAction.APPROVE, GateAction.REJECT)
    assert packet.artifact_refs["mission_brief_id"] == "mission_brief:mission-001"
    assert packet.decision_history[0].action == GateAction.APPROVE
    assert packet.review_package.goal_brief.goal == "Build a user service"


def test_snapshot_for_mission_marks_current_gate_waiting() -> None:
    service = GateService()

    snapshot = service.snapshot_for_mission(
        gate=GateName.GATE_B,
        current_gate=GateName.GATE_B,
        gate_history=(
            GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
        ),
    )

    assert snapshot.status == GateStatus.WAITING
    assert snapshot.last_decision is None
