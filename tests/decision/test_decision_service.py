from __future__ import annotations

import pytest

from codemesh.decision import DecisionError, DecisionService, ViewpointCard, ViewpointRole


def test_build_bundle_produces_complete_decision_chain() -> None:
    bundle = DecisionService().build_bundle("Build a user service")

    assert bundle.mission_brief.goal == "Build a user service"
    assert len(bundle.cards) == 4
    assert bundle.option_memo.recommended_option
    assert bundle.option_memo.modules == ("app", "api")


def test_build_bundle_applies_human_revise_guidance() -> None:
    bundle = DecisionService().build_bundle(
        "Build a user service",
        revision_comments=(
            "Add governance policy review and execution workspace tracing.",
        ),
    )

    assert "human_revision_guidance_applied" in bundle.mission_brief.constraints
    assert "governance" in bundle.option_memo.modules
    assert "execution" in bundle.option_memo.modules
    assert "Human revise guidance:" in bundle.option_memo.rationale
    assert any(
        "human revise:" in evidence
        for card in bundle.cards
        for evidence in card.evidence
    )


def test_build_bundle_prioritizes_latest_revision_comment() -> None:
    bundle = DecisionService().build_bundle(
        "Build a user service",
        revision_comments=(
            "First revision: add QA.",
            "Second revision: prioritize governance.",
        ),
    )

    assert "Second revision: prioritize governance." in bundle.option_memo.rationale
    assert "First revision: add QA." in bundle.option_memo.rationale
    assert (
        bundle.option_memo.rationale.index("Second revision: prioritize governance.")
        < bundle.option_memo.rationale.index("First revision: add QA.")
    )


def test_build_mission_brief_rejects_empty_request() -> None:
    with pytest.raises(DecisionError):
        DecisionService().build_mission_brief("   ")


def test_decide_requires_critic_and_scout_cards() -> None:
    service = DecisionService()
    brief = service.build_mission_brief("Build a user service")

    with pytest.raises(DecisionError):
        service.decide(
            brief,
            (
                ViewpointCard(
                    role=ViewpointRole.STRATEGIST,
                    summary="x",
                    recommendation="start with bounded contracts",
                ),
                ViewpointCard(
                    role=ViewpointRole.EXPLORER,
                    summary="y",
                    recommendation="expand after first slice",
                ),
            ),
        )
