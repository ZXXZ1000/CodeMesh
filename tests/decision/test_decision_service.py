from __future__ import annotations

import logging

import pytest

from codemesh.decision import (
    DecisionBundle,
    DecisionError,
    DecisionService,
    PromptContractRole,
    ViewpointCard,
    ViewpointRole,
)


@pytest.fixture(autouse=True)
def _clear_decision_strategy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODEMESH_USE_LLM_DECISION", raising=False)
    monkeypatch.delenv("CODEMESH_CODEX_MODEL", raising=False)


class FakeStrategy:
    def __init__(
        self,
        *,
        bundle: DecisionBundle | None = None,
        error: Exception | None = None,
    ) -> None:
        self._bundle = bundle
        self._error = error
        self.calls: list[tuple[str, object | None, tuple[str, ...]]] = []

    def build_bundle(
        self,
        raw_request: str,
        coding_profile: object | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback=None,
    ) -> DecisionBundle:
        del progress_callback
        self.calls.append((raw_request, coding_profile, revision_comments))
        if self._error is not None:
            raise self._error
        assert self._bundle is not None
        return self._bundle


def test_build_bundle_produces_complete_decision_chain() -> None:
    bundle = DecisionService().build_bundle("Build a user service")

    assert bundle.mission_brief.goal == "Build a user service"
    assert bundle.mission_brief.in_scope
    assert bundle.mission_brief.out_of_scope
    assert bundle.mission_brief.risk_boundaries
    assert len(bundle.cards) == 4
    assert bundle.option_memo.recommended_option
    assert bundle.option_memo.modules == ("app", "api")
    assert bundle.product_document.goal == "Build a user service"
    assert bundle.product_document.recommended_option == bundle.option_memo.recommended_option
    assert bundle.product_document.product_narrative
    assert len(bundle.product_document.user_stories) == 3
    assert bundle.product_document.user_stories[0].description.startswith("As an")
    assert bundle.product_document.viewpoints


def test_mission_brief_can_project_goal_brief_view() -> None:
    brief = DecisionService().build_mission_brief("Build a user service")

    goal_brief = brief.as_goal_brief()

    assert goal_brief.goal == brief.goal
    assert goal_brief.in_scope == brief.in_scope
    assert goal_brief.out_of_scope == brief.out_of_scope
    assert goal_brief.acceptance_criteria == brief.acceptance_criteria


def test_get_prompt_contracts_returns_all_five_roles() -> None:
    contracts = DecisionService().get_prompt_contracts()

    assert tuple(contract.role for contract in contracts) == (
        PromptContractRole.PRODUCT_STRATEGIST,
        PromptContractRole.JTBD_ANALYST,
        PromptContractRole.UX_FLOW_DESIGNER,
        PromptContractRole.BUSINESS_RISK_ANALYST,
        PromptContractRole.PRODUCT_INTEGRATOR,
    )


def test_each_prompt_contract_contains_negative_examples() -> None:
    contracts = DecisionService().get_prompt_contracts()

    assert all(contract.negative_example for contract in contracts)
    assert all(contract.required_output_schema for contract in contracts)


def test_get_prompt_contract_supports_enum_and_string_role_lookup() -> None:
    service = DecisionService()

    strategist_by_enum = service.get_prompt_contract(PromptContractRole.PRODUCT_STRATEGIST)
    strategist_by_string = service.get_prompt_contract("Strategist")

    assert strategist_by_enum == strategist_by_string
    assert strategist_by_enum.role is PromptContractRole.PRODUCT_STRATEGIST
    assert strategist_by_enum.allowed_inputs
    assert strategist_by_enum.forbidden_behaviors
    assert strategist_by_enum.system_prompt_template


def test_get_system_prompt_returns_human_reusable_role_prompt() -> None:
    service = DecisionService()

    prompt = service.get_system_prompt(PromptContractRole.JTBD_ANALYST)

    assert "You are the JTBD Analyst." in prompt
    assert "response_markdown" in prompt
    assert "implementation_path" in prompt
    assert "user trigger" in prompt


def test_build_bundle_regression_keeps_existing_four_viewpoint_cards() -> None:
    bundle = DecisionService().build_bundle("Build a user service")

    assert tuple(card.role for card in bundle.cards) == (
        ViewpointRole.PRODUCT_STRATEGIST,
        ViewpointRole.JTBD_ANALYST,
        ViewpointRole.UX_FLOW_DESIGNER,
        ViewpointRole.BUSINESS_RISK_ANALYST,
    )


def test_collect_viewpoints_produces_complete_human_readable_cards() -> None:
    service = DecisionService()
    brief = service.build_mission_brief("Build a user service")

    cards = service.collect_viewpoints(brief)

    assert len(cards) == 4
    for card in cards:
        assert card.position
        assert card.proposal
        assert card.critical_analysis
        assert card.convergence_advice
        assert card.response_markdown
        assert len(card.implementation_path) >= 3
        assert "## Proposal" in card.response_markdown
        assert "## Implementation Path" in card.response_markdown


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
    assert bundle.product_document.revision_comments == (
        "Add governance policy review and execution workspace tracing.",
    )
    assert any(
        "human revise:" in evidence
        for card in bundle.cards
        for evidence in card.evidence
    )
    assert any(
        card.convergence_advice
        and "Latest human revise guidance:" in card.convergence_advice
        for card in bundle.cards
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


def test_build_bundle_supports_strategy_injection() -> None:
    expected_bundle = DecisionService().build_bundle("Build a user service")
    strategy = FakeStrategy(bundle=expected_bundle)

    bundle = DecisionService(strategy=strategy).build_bundle(
        "Build a user service",
        revision_comments=("Respect module boundaries.",),
    )

    assert bundle == expected_bundle
    assert strategy.calls == [
        (
            "Build a user service",
            None,
            ("Respect module boundaries.",),
        )
    ]


def test_build_bundle_uses_env_controlled_llm_strategy_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_bundle = DecisionService().build_bundle("Build a user service")
    strategy = FakeStrategy(bundle=expected_bundle)
    captured: dict[str, str] = {}

    def fake_build_llm_strategy(self: DecisionService, model: str) -> FakeStrategy:
        captured["model"] = model
        return strategy

    monkeypatch.setenv("CODEMESH_USE_LLM_DECISION", "true")
    monkeypatch.setenv("CODEMESH_CODEX_MODEL", "gpt-custom")
    monkeypatch.setattr(DecisionService, "_build_llm_strategy", fake_build_llm_strategy)

    bundle = DecisionService().build_bundle("Build a user service")

    assert bundle == expected_bundle
    assert captured == {"model": "gpt-custom"}
    assert strategy.calls == [("Build a user service", None, ())]


def test_build_bundle_uses_default_model_for_env_controlled_llm_strategy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected_bundle = DecisionService().build_bundle("Build a user service")
    strategy = FakeStrategy(bundle=expected_bundle)
    captured: dict[str, str] = {}

    def fake_build_llm_strategy(self: DecisionService, model: str) -> FakeStrategy:
        captured["model"] = model
        return strategy

    monkeypatch.setenv("CODEMESH_USE_LLM_DECISION", "true")
    monkeypatch.setattr(DecisionService, "_build_llm_strategy", fake_build_llm_strategy)

    bundle = DecisionService().build_bundle("Build a user service")

    assert bundle == expected_bundle
    assert captured == {"model": "gpt-5.4"}
    assert strategy.calls == [("Build a user service", None, ())]


def test_build_bundle_falls_back_to_rule_strategy_when_llm_strategy_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = DecisionService(strategy=FakeStrategy(error=RuntimeError("llm provider exploded")))

    with caplog.at_level(logging.ERROR):
        bundle = service.build_bundle("Build a user service")

    assert "llm_decision_fallback" in bundle.mission_brief.constraints
    assert "LLM decision failed and DecisionService fell back to the rule-based strategy." in (
        bundle.option_memo.rationale
    )
    assert "llm provider exploded" in bundle.option_memo.rationale
    assert "llm_decision_fallback" in bundle.option_memo.risks
    assert "LLM decision strategy failed; falling back to rule-based decision bundle." in (
        caplog.text
    )


def test_build_bundle_raises_when_rule_fallback_is_disabled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = DecisionService(
        strategy=FakeStrategy(error=RuntimeError("llm provider exploded")),
        allow_rule_fallback=False,
    )

    with caplog.at_level(logging.ERROR), pytest.raises(
        DecisionError,
        match="LLM decision strategy failed with rule fallback disabled: llm provider exploded",
    ):
        service.build_bundle("Build a user service")

    assert "LLM decision strategy failed and rule fallback is disabled." in caplog.text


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
                    role=ViewpointRole.PRODUCT_STRATEGIST,
                    summary="x",
                    recommendation="start with bounded contracts",
                ),
                ViewpointCard(
                    role=ViewpointRole.UX_FLOW_DESIGNER,
                    summary="y",
                    recommendation="expand after first slice",
                ),
            ),
        )
