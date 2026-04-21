from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence

import pytest

from codemesh.architecture import (
    ArchitectureApprovalVerdict,
    ArchitectureError,
    ArchitectureRole,
    LlmArchitectureStrategy,
)
from codemesh.artifacts import CodingProfile
from codemesh.decision import MissionBrief, OptionMemo, ProductDocument
from codemesh.planning import PlanningService


class FakeProvider:
    model = "fake-model"

    def __init__(self, responses: Sequence[str | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str | None]] = []

    def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        self.calls.append((prompt, system_prompt))
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        yield self.generate(prompt, system_prompt)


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


def test_build_bundle_executes_all_six_architecture_roles() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "Judge reuse before freezing architecture.",
                    "recommendation": "Keep reuse/vendor/fork/rebuild explicit.",
                    "evidence": ["approved modules", "revision comments"],
                    "risks": ["license review", "maturity uncertainty"],
                }
            ),
            json.dumps(
                {
                    "summary": "Freeze one coherent system shape.",
                    "recommendation": "Keep module ownership explicit.",
                    "evidence": ["approved modules", "product goal"],
                    "risks": ["scope drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Boundaries must stay sharp.",
                    "recommendation": "Keep module ownership isolated.",
                    "response_markdown": (
                        "# Domain Boundary Architect\n\n"
                        "- Keep `app` and `api` separate."
                    ),
                    "evidence": ["owned paths"],
                    "risks": ["shared leak"],
                }
            ),
            json.dumps(
                {
                    "summary": "Interfaces must stay explicit.",
                    "recommendation": "Use contracts, not chat context.",
                    "evidence": ["interface_contracts"],
                    "risks": ["implicit coordination"],
                }
            ),
            json.dumps(
                {
                    "summary": "Reliability constraints belong in the review package.",
                    "recommendation": "Carry risk boundaries into architecture.",
                    "evidence": ["risk boundaries"],
                    "risks": ["late failure discovery"],
                }
            ),
            json.dumps(
                {
                    "summary": "Delivery slices must inherit architecture boundaries.",
                    "recommendation": "Keep branch tasks module-scoped.",
                    "evidence": ["task decomposition rules"],
                    "risks": ["cross-module coupling"],
                }
            ),
            json.dumps(
                {
                    "summary": "The package is ready for Gate B.",
                    "recommendation": (
                        "Approve only if module graph and interfaces stay inside scope."
                    ),
                    "approval_verdict": "approve",
                    "evidence": ["prior cards", "architecture document"],
                    "risks": ["approval ambiguity"],
                }
            ),
        ]
    )
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()

    bundle = strategy.build_bundle(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
        revision_comments=("old note", "latest note"),
    )

    assert tuple(card.role for card in bundle.cards) == (
        ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST,
        ArchitectureRole.SYSTEM_ARCHITECT,
        ArchitectureRole.DOMAIN_BOUNDARY_ARCHITECT,
        ArchitectureRole.DATA_API_ARCHITECT,
        ArchitectureRole.RELIABILITY_SECURITY_ARCHITECT,
        ArchitectureRole.DELIVERY_ARCHITECT,
        ArchitectureRole.ARCHITECTURE_INTEGRATOR,
    )
    assert bundle.oss_leverage_memo.decision
    assert bundle.architecture_document.approved_product_modules == ("app", "api")
    assert bundle.architecture_document.recommended_modules == ("app", "api")
    assert bundle.cards[0].response_markdown is not None
    assert "## Recommendation" in bundle.cards[0].response_markdown
    assert bundle.cards[-1].approval_verdict is ArchitectureApprovalVerdict.APPROVE
    integrator_prompt, integrator_system_prompt = provider.calls[-1]
    assert "Prior architecture cards:" in integrator_prompt
    assert "latest note" in integrator_prompt
    assert "Deterministic architecture document:" in integrator_prompt
    assert integrator_system_prompt is not None
    assert "You are the architecture_integrator." in integrator_system_prompt
    assert "approval_verdict" in integrator_system_prompt


def test_collect_viewpoints_uses_deterministic_architecture_document_as_context() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "s1",
                    "recommendation": "r1",
                    "evidence": ["e1"],
                    "risks": ["k1"],
                }
            )
        ]
        + [
            json.dumps(
                {
                    "summary": f"s{index}",
                    "recommendation": f"r{index}",
                    "evidence": [f"e{index}"],
                    "risks": [f"k{index}"],
                }
            )
            for index in range(2, 8)
        ]
    )
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()
    architecture_document = PlanningService().build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
    )

    cards = strategy.collect_viewpoints(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        architecture_document=architecture_document,
        revision_comments=("latest note",),
    )

    assert len(cards) == 7
    first_prompt, first_system_prompt = provider.calls[0]
    assert "Approved product document:" in first_prompt
    assert "Mission brief:" in first_prompt
    assert "Approved option memo:" in first_prompt
    assert "Deterministic architecture document:" in first_prompt
    assert first_system_prompt is not None
    assert "response_markdown" in first_system_prompt


def test_collect_viewpoints_normalizes_stringified_list_fields() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "['Judge reuse first', 'Keep scope frozen']",
                    "recommendation": "['Reuse only if the module boundary survives']",
                    "evidence": "['approved modules', 'revision comments']",
                    "risks": "['license review', 'maturity uncertainty']",
                }
            )
        ]
        + [
            json.dumps(
                {
                    "summary": f"s{index}",
                    "recommendation": f"r{index}",
                    "evidence": [f"e{index}"],
                    "risks": [f"k{index}"],
                }
            )
            for index in range(2, 8)
        ]
    )
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()
    architecture_document = PlanningService().build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
    )

    cards = strategy.collect_viewpoints(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        architecture_document=architecture_document,
    )

    assert cards[0].summary == "Judge reuse first; Keep scope frozen"
    assert cards[0].recommendation == "Reuse only if the module boundary survives"
    assert cards[0].evidence == ("approved modules", "revision comments")
    assert cards[0].risks == ("license review", "maturity uncertainty")


def test_collect_viewpoints_normalizes_integrator_verdict_and_markdown() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": f"s{index}",
                    "recommendation": f"r{index}",
                    "evidence": [f"e{index}"],
                    "risks": [f"k{index}"],
                }
            )
            for index in range(1, 7)
        ]
        + [
            json.dumps(
                {
                    "summary": "Current architecture is not ready.",
                    "recommendation": "Revise the module graph before freeze.",
                    "approval_verdict": "revise",
                    "blocking_items": ["Split coarse modules", "Freeze direct traceability"],
                    "must_fix_before_freeze": "['replace compiler jargon', 'dedupe risks']",
                    "response_markdown": [
                        "# Architecture Integrator",
                        "",
                        "## Approval Verdict",
                        "revise",
                    ],
                    "evidence": ["prior cards"],
                    "risks": ["approval ambiguity", "approval ambiguity"],
                }
            )
        ]
    )
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()
    architecture_document = PlanningService().build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
    )

    cards = strategy.collect_viewpoints(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        architecture_document=architecture_document,
    )

    integrator = cards[-1]
    assert integrator.approval_verdict is ArchitectureApprovalVerdict.REVISE
    assert integrator.blocking_items == ("Split coarse modules", "Freeze direct traceability")
    assert integrator.must_fix_before_freeze == ("replace compiler jargon", "dedupe risks")
    assert integrator.risks == ("approval ambiguity",)
    assert integrator.response_markdown == "# Architecture Integrator\n## Approval Verdict\nrevise"


def test_collect_viewpoints_infers_integrator_approval_from_markdown_and_none_strings() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": f"s{index}",
                    "recommendation": f"r{index}",
                    "evidence": [f"e{index}"],
                    "risks": [f"k{index}"],
                }
            )
            for index in range(1, 7)
        ]
        + [
            json.dumps(
                {
                    "summary": "Single-module notebrief remains the frozen compatibility boundary.",
                    "recommendation": (
                        "Approve the frozen notebrief slice as the smallest complete "
                        "compatibility change."
                    ),
                    "blocking_items": (
                        "None. The revision comments are already satisfied by making "
                        "docs ownership explicit."
                    ),
                    "must_fix_before_freeze": "None. The freeze conditions are already met.",
                    "response_markdown": (
                        "Approved.\n"
                        "The notebrief boundary explicitly owns code, tests, docs, and "
                        "shipped examples.\n"
                        "No blocking items remain."
                    ),
                    "evidence": ["role cards"],
                    "risks": ["legacy behavior regression", "legacy behavior regression"],
                }
            )
        ]
    )
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()
    architecture_document = PlanningService().build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        modules=("app", "api"),
    )

    cards = strategy.collect_viewpoints(
        product_document=product_document,
        mission_brief=brief,
        option_memo=option_memo,
        architecture_document=architecture_document,
    )

    integrator = cards[-1]
    assert integrator.approval_verdict is ArchitectureApprovalVerdict.APPROVE
    assert integrator.blocking_items == ()
    assert integrator.must_fix_before_freeze == ()
    assert integrator.risks == ("legacy behavior regression",)


def test_strategy_wraps_provider_failure_in_architecture_error() -> None:
    provider = FakeProvider([RuntimeError("cli boom")])
    strategy = LlmArchitectureStrategy(provider, planning_service=PlanningService())
    product_document, brief, option_memo = _build_inputs()

    with pytest.raises(
        ArchitectureError,
        match="open_source_leverage_analyst generation failed: cli boom",
    ):
        strategy.build_bundle(
            product_document=product_document,
            mission_brief=brief,
            option_memo=option_memo,
            modules=("app", "api"),
        )
