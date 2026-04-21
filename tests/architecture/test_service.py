import logging

import pytest

from codemesh.architecture import (
    ArchitectureBundle,
    ArchitectureError,
    ArchitectureRole,
    ArchitectureService,
)
from codemesh.artifacts import CodingProfile
from codemesh.decision import MissionBrief, OptionMemo, ProductDocument


def _build_inputs() -> tuple[ProductDocument, MissionBrief, OptionMemo]:
    product_document = ProductDocument(
        title="Build a user service",
        goal="Build a user service",
        problem_statement="Converge the first approved slice.",
        target_outcome="Approve one bounded service slice before execution.",
        user_value="Keep the first delivery auditable and small.",
        acceptance_criteria=("module boundaries are explicit",),
        constraints=("no mock runtime mainline",),
        recommended_option="service_first_contract_slice",
        recommended_modules=("app", "api"),
        decision_rationale="Prefer explicit service boundaries first.",
    )
    brief = MissionBrief(
        goal="Build a user service",
        in_scope=("app module", "api module"),
        out_of_scope=("multi-tenant rewrite",),
        risk_boundaries=("no mock runtime mainline",),
        acceptance_criteria=("module boundaries are explicit",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )
    option_memo = OptionMemo(
        recommended_option="service_first_contract_slice",
        rationale="Prefer explicit service boundaries first.",
        modules=("app", "api"),
    )
    return product_document, brief, option_memo


class FakeStrategy:
    def __init__(
        self,
        *,
        bundle: ArchitectureBundle | None = None,
        error: Exception | None = None,
    ) -> None:
        self._bundle = bundle
        self._error = error
        self.calls: list[tuple[tuple[str, ...], tuple[str, ...]]] = []

    def build_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: object | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback=None,
    ) -> ArchitectureBundle:
        del (
            product_document,
            mission_brief,
            option_memo,
            product_document_ref,
            plan_template,
            progress_callback,
        )
        self.calls.append((modules, revision_comments))
        if self._error is not None:
            raise self._error
        assert self._bundle is not None
        return self._bundle


def test_architecture_service_builds_bundle_from_approved_product_document() -> None:
    service = ArchitectureService()
    product_document, brief, option_memo = _build_inputs()

    bundle = service.build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
        product_document_ref="product_document:mission-123",
    )

    assert bundle.architecture_document.goal == "Build a user service"
    assert bundle.architecture_document.product_document_ref == "product_document:mission-123"
    assert bundle.architecture_document.review_synthesis
    assert bundle.architecture_document.approval_recommendation is not None
    assert bundle.architecture_document.approval_recommendation.startswith("approve:")
    assert bundle.architecture_document.review_risks
    assert bundle.architecture_document.architecture_invariants
    assert "Architecture integrator summary:" in bundle.architecture_document.decision_rationale
    assert "Approval verdict: approve" in bundle.architecture_document.decision_rationale
    assert bundle.oss_leverage_memo.decision
    assert len(bundle.cards) == 7
    assert bundle.cards[0].role == ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST


def test_architecture_service_exposes_role_prompts() -> None:
    service = ArchitectureService()

    prompt = service.get_system_prompt(ArchitectureRole.DELIVERY_ARCHITECT)

    assert "delivery_architect" in prompt
    assert "Do not let atomic executors define their own scope." in prompt
    assert "Use approval language" in prompt
    assert "response_markdown" in prompt
    assert "required_branches" in prompt


def test_architecture_service_supports_strategy_injection() -> None:
    product_document, brief, option_memo = _build_inputs()
    expected_bundle = ArchitectureService().build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
    )
    strategy = FakeStrategy(bundle=expected_bundle)

    bundle = ArchitectureService(strategy=strategy).build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
        revision_comments=("Respect strict ownership.",),
    )

    assert bundle == expected_bundle
    assert strategy.calls == [(("app", "api"), ("Respect strict ownership.",))]


def test_architecture_service_falls_back_to_rule_bundle_when_strategy_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = ArchitectureService(strategy=FakeStrategy(error=RuntimeError("llm exploded")))
    product_document, brief, option_memo = _build_inputs()

    with caplog.at_level(logging.ERROR):
        bundle = service.build_bundle(
            product_document=product_document,
            mission_brief=brief,
            option_memo=option_memo,
            modules=("app", "api"),
        )

    assert "llm_architecture_fallback" in bundle.architecture_document.implementation_constraints
    assert (
        "LLM architecture failed and ArchitectureService fell back to the rule-based strategy."
        in bundle.architecture_document.decision_rationale
    )
    assert "llm exploded" in bundle.architecture_document.decision_rationale
    assert (
        "LLM architecture strategy failed; falling back to rule-based architecture bundle."
        in caplog.text
    )


def test_architecture_service_raises_when_rule_fallback_is_disabled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    service = ArchitectureService(
        strategy=FakeStrategy(error=RuntimeError("llm exploded")),
        allow_rule_fallback=False,
    )
    product_document, brief, option_memo = _build_inputs()

    with caplog.at_level(logging.ERROR), pytest.raises(
        ArchitectureError,
        match="LLM architecture strategy failed with rule fallback disabled: llm exploded",
    ):
        service.build_bundle(
            product_document=product_document,
            mission_brief=brief,
            option_memo=option_memo,
            modules=("app", "api"),
        )

    assert "LLM architecture strategy failed and rule fallback is disabled." in caplog.text
