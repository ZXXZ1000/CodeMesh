import pytest
from pydantic import ValidationError

from codemesh.decision import (
    MissionBrief,
    OptionMemo,
    ProductDocument,
    ViewpointCard,
    ViewpointRole,
)
from codemesh.gates import (
    GateAction,
    GateAReviewPackage,
    GateDecision,
    GateName,
    GatePacket,
    GateSnapshot,
    GateStatus,
)


def test_revise_requires_comment() -> None:
    with pytest.raises(ValidationError):
        GateDecision(gate=GateName.GATE_A, action=GateAction.REVISE)


def test_gate_snapshot_keeps_last_decision() -> None:
    decision = GateDecision(
        gate=GateName.GATE_B,
        action=GateAction.APPROVE,
    )

    snapshot = GateSnapshot(
        gate=GateName.GATE_B,
        status=GateStatus.DECIDED,
        last_decision=decision,
    )

    assert snapshot.last_decision is not None
    assert snapshot.last_decision.action == GateAction.APPROVE


def test_gate_packet_wraps_review_package() -> None:
    brief = MissionBrief(
        goal="Build a user service",
        acceptance_criteria=("pytest passes",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    packet = GatePacket(
        mission_id="mission-001",
        gate=GateName.GATE_A,
        status=GateStatus.WAITING,
        current_phase="gate_a_pending",
        current_gate=GateName.GATE_A,
        allowed_actions=(GateAction.APPROVE, GateAction.REVISE, GateAction.REJECT),
        summary="ready for review",
        review_package=GateAReviewPackage(
            product_document=ProductDocument.from_decision(
                brief,
                (
                    ViewpointCard(
                        role=ViewpointRole.PRODUCT_STRATEGIST,
                        summary="typed boundaries reduce drift",
                        recommendation="prefer contracts first",
                    ),
                ),
                OptionMemo(
                    recommended_option="service_first_contract_slice",
                    rationale="keep boundaries explicit",
                ),
            ),
            goal_brief=brief.as_goal_brief(),
            brief=brief,
            option_memo=OptionMemo(
                recommended_option="service_first_contract_slice",
                rationale="keep boundaries explicit",
            ),
            cards=(
                ViewpointCard(
                    role=ViewpointRole.PRODUCT_STRATEGIST,
                    summary="typed boundaries reduce drift",
                    recommendation="prefer contracts first",
                ),
            ),
        ),
    )

    assert packet.review_package.brief.goal == "Build a user service"
    assert packet.review_package.product_document.goal == "Build a user service"
    assert packet.review_package.goal_brief.goal == "Build a user service"
    assert packet.allowed_actions[1] == GateAction.REVISE
