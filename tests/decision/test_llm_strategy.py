from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import pytest

from codemesh.artifacts import CodingProfile
from codemesh.decision import (
    DecisionBundle,
    DecisionError,
    LlmDecisionStrategy,
    MissionBrief,
    ViewpointCard,
    ViewpointRole,
)


class FakeProvider:
    model = "fake-model"

    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = responses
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


def test_build_brief_uses_contract_prompt_and_parses_payload() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "goal": "Implement the LLM decision loop",
                    "constraints": ["tests_required", "json_only"],
                    "deliverables": ["mission brief", "viewpoint cards"],
                    "acceptance_criteria": ["decision output is structured"],
                    "coding_profile": {
                        "language": "python",
                        "runtime": "3.11",
                        "test_framework": "pytest",
                        "formatter": "ruff",
                        "linter": "ruff",
                        "type_checker": "mypy --strict",
                        "module_structure": "package_by_business",
                    },
                }
            )
        ]
    )
    strategy = LlmDecisionStrategy(provider)

    brief = strategy.build_brief(
        "Implement the LLM decision loop",
        revision_comments=("older revision", "latest revision"),
    )

    assert brief.goal == "Implement the LLM decision loop"
    assert brief.constraints == ("tests_required", "json_only")
    prompt, system_prompt = provider.calls[0]
    assert "Raw request:" in prompt
    assert "latest revision" in prompt
    assert "older revision" in prompt
    assert "Do not invent external research" in prompt
    assert system_prompt is not None
    assert "You are the Product Strategist." in system_prompt


def test_collect_viewpoints_builds_all_four_roles_and_renders_missing_markdown() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "Bound the slice.",
                    "recommendation": "Start with contracts.",
                    "position": "Keep it small.",
                    "proposal": "Ship the minimum spine.",
                    "implementation_path": ["Define contracts", "Implement provider"],
                    "critical_analysis": "Big rewrites are noise.",
                    "convergence_advice": "Approve the smallest slice.",
                    "evidence": ["raw_request", "constraints"],
                    "risks": ["scope drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Stay typed.",
                    "recommendation": "Use conservative Python boundaries.",
                    "position": "Typed modules win.",
                    "proposal": "Keep provider and strategy separate.",
                    "implementation_path": ["Model outputs", "Validate JSON"],
                    "critical_analysis": "Skipping types leaks bugs.",
                    "convergence_advice": "Keep interfaces explicit.",
                    "response_markdown": "# JTBD Analyst View",
                    "evidence": ["coding_profile"],
                    "risks": ["typing drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Leave room for growth.",
                    "recommendation": "Keep extension seams at module boundaries.",
                    "position": "Future hooks, not future code.",
                    "proposal": "Keep adapters swappable.",
                    "implementation_path": ["Stabilize contract", "Add hooks later"],
                    "critical_analysis": "Speculative code expands scope.",
                    "convergence_advice": "Document seams only.",
                    "evidence": ["deliverables"],
                    "risks": ["future coupling"],
                }
            ),
            json.dumps(
                {
                    "summary": "Expose merge risks early.",
                    "recommendation": "Lock ownership and JSON contracts.",
                    "position": "Unclear ownership is a blocker.",
                    "proposal": "Validate every role output.",
                    "implementation_path": ["Name risks", "Reject invalid payloads"],
                    "critical_analysis": "Hidden coupling will break later.",
                    "convergence_advice": "Review critic output before execution.",
                    "evidence": "prior cards\nowned paths",
                    "risks": "merge hazards\ncontract leaks",
                }
            ),
        ]
    )
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("viewpoint cards",),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    cards = strategy.collect_viewpoints(
        brief,
        revision_comments=("old comment", "latest comment"),
    )

    assert tuple(card.role for card in cards) == (
        ViewpointRole.PRODUCT_STRATEGIST,
        ViewpointRole.JTBD_ANALYST,
        ViewpointRole.UX_FLOW_DESIGNER,
        ViewpointRole.BUSINESS_RISK_ANALYST,
    )
    assert "## Proposal" in cards[0].response_markdown
    critic_prompt, critic_system_prompt = provider.calls[-1]
    assert "Prior viewpoint cards:" in critic_prompt
    assert "latest comment" in critic_prompt
    assert critic_system_prompt is not None
    assert "You are the Business-Risk Analyst." in critic_system_prompt
    assert "user trigger" in provider.calls[1][1]


def test_collect_viewpoints_normalizes_stringified_list_fields() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "['Bound the slice', 'Keep it testable']",
                    "recommendation": "['Start with contracts', 'Keep the slice auditable']",
                    "position": "Keep it small.",
                    "proposal": "Ship the minimum spine.",
                    "implementation_path": "['Define contracts', 'Implement provider']",
                    "critical_analysis": "Big rewrites are noise.",
                    "convergence_advice": "Approve the smallest slice.",
                    "evidence": "['raw_request', 'constraints']",
                    "risks": "['scope drift', 'contract leaks']",
                }
            ),
            json.dumps(
                {
                    "summary": "Stay typed.",
                    "recommendation": "Use conservative Python boundaries.",
                    "position": "Typed modules win.",
                    "proposal": "Keep provider and strategy separate.",
                    "implementation_path": ["Model outputs", "Validate JSON"],
                    "critical_analysis": "Skipping types leaks bugs.",
                    "convergence_advice": "Keep interfaces explicit.",
                    "response_markdown": "# JTBD Analyst View",
                    "evidence": ["coding_profile"],
                    "risks": ["typing drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Leave room for growth.",
                    "recommendation": "Keep extension seams at module boundaries.",
                    "position": "Future hooks, not future code.",
                    "proposal": "Keep adapters swappable.",
                    "implementation_path": ["Stabilize contract", "Add hooks later"],
                    "critical_analysis": "Speculative code expands scope.",
                    "convergence_advice": "Document seams only.",
                    "evidence": ["deliverables"],
                    "risks": ["future coupling"],
                }
            ),
            json.dumps(
                {
                    "summary": "Expose merge risks early.",
                    "recommendation": "Lock ownership and JSON contracts.",
                    "position": "Unclear ownership is a blocker.",
                    "proposal": "Validate every role output.",
                    "implementation_path": ["Name risks", "Reject invalid payloads"],
                    "critical_analysis": "Hidden coupling will break later.",
                    "convergence_advice": "Review critic output before execution.",
                    "evidence": "prior cards\nowned paths",
                    "risks": "merge hazards\ncontract leaks",
                }
            ),
        ]
    )
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("viewpoint cards",),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    cards = strategy.collect_viewpoints(brief)

    assert cards[0].summary == "Bound the slice; Keep it testable"
    assert cards[0].recommendation == "Start with contracts; Keep the slice auditable"
    assert cards[0].implementation_path == ("Define contracts", "Implement provider")
    assert cards[0].evidence == ("raw_request", "constraints")
    assert cards[0].risks == ("scope drift", "contract leaks")


def test_collect_viewpoints_normalizes_markdown_arrays_and_escaped_newlines() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "Bound the slice.",
                    "recommendation": "Start with contracts.",
                    "position": "Keep it small.",
                    "proposal": "Ship the minimum spine.",
                    "implementation_path": ["Define contracts", "Implement provider"],
                    "critical_analysis": "Big rewrites are noise.",
                    "convergence_advice": "Approve the smallest slice.",
                    "response_markdown": [
                        "# Product Strategist View",
                        "",
                        "## Summary",
                        "Bound the slice.",
                    ],
                    "evidence": ["raw_request"],
                    "risks": ["scope drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Stay typed.",
                    "recommendation": "Use conservative Python boundaries.",
                    "position": "Typed modules win.",
                    "proposal": (
                        "When an operator starts the flow, I want explicit types, "
                        "so I can trust the output."
                    ),
                    "implementation_path": ["Model outputs", "Validate JSON"],
                    "critical_analysis": "Skipping types leaks bugs.",
                    "convergence_advice": "Keep interfaces explicit.",
                    "response_markdown": (
                        "# JTBD Analyst View\\n\\n## Job Story\\n"
                        "When the operator starts, I want typed outputs, "
                        "so I can trust the result."
                    ),
                    "evidence": ["coding_profile"],
                    "risks": ["typing drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Leave room for growth.",
                    "recommendation": "Keep extension seams at module boundaries.",
                    "position": "Future hooks, not future code.",
                    "proposal": "Keep adapters swappable.",
                    "implementation_path": ["Stabilize contract", "Add hooks later"],
                    "critical_analysis": "Speculative code expands scope.",
                    "convergence_advice": "Document seams only.",
                    "evidence": ["deliverables"],
                    "risks": ["future coupling"],
                }
            ),
            json.dumps(
                {
                    "summary": "Expose merge risks early.",
                    "recommendation": "Lock ownership and JSON contracts.",
                    "position": "Unclear ownership is a blocker.",
                    "proposal": "Validate every role output.",
                    "implementation_path": ["Name risks", "Reject invalid payloads"],
                    "critical_analysis": "Hidden coupling will break later.",
                    "convergence_advice": "Review critic output before execution.",
                    "evidence": ["prior cards"],
                    "risks": ["merge hazards"],
                }
            ),
        ]
    )
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("viewpoint cards",),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    cards = strategy.collect_viewpoints(brief)

    assert cards[0].response_markdown == "# Product Strategist View\n## Summary\nBound the slice."
    assert "## Job Story" in cards[1].response_markdown
    assert "\\n" not in cards[1].response_markdown


def test_decide_parses_option_memo_and_includes_viewpoint_context() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "recommended_option": "llm_decision_slice",
                    "rationale": "It keeps the loop real and bounded.",
                    "risks": ["cli timeout", "json drift"],
                    "modules": "decision\nllm",
                    "rejected_options": ["rule_only_fallback"],
                }
            )
        ]
    )
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("mission brief", "option memo"),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )
    cards = _build_cards()

    memo = strategy.decide(
        brief,
        cards,
        revision_comments=("old note", "latest note"),
    )

    assert memo.recommended_option == "llm_decision_slice"
    assert memo.modules == ("decision", "llm")
    prompt, system_prompt = provider.calls[0]
    assert "Viewpoint cards:" in prompt
    assert "Module output contract:" in prompt
    assert "stable `snake_case` identifiers only" in prompt
    assert "Do not elevate internal control or approval infrastructure" in prompt
    assert "latest note" in prompt
    assert system_prompt is not None
    assert "You are the Product Integrator." in system_prompt
    assert "reuse existing surface names" in system_prompt
    assert "do not promote internal control or approval infrastructure" in system_prompt
    assert (
        "Do not turn product approval vocabulary into architecture decomposition "
        "vocabulary." in system_prompt
    )


def test_decide_filters_architecture_only_module_labels() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "recommended_option": "llm_decision_slice",
                    "rationale": "Keep the slice grounded in user-visible surfaces.",
                    "risks": ["json drift", "scope drift", "scope drift"],
                    "modules": [
                        "decision",
                        "canonical_selector_registry",
                        "verification_tests_and_docs_sync",
                        "llm",
                    ],
                    "rejected_options": ["rule_only_fallback"],
                }
            )
        ]
    )
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("mission brief", "option memo"),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    memo = strategy.decide(brief, _build_cards())

    assert memo.modules == ("decision", "llm")
    assert memo.risks == ("json drift", "scope drift")


def test_strategy_wraps_provider_failure_in_decision_error() -> None:
    provider = FakeProvider([RuntimeError("cli boom")])
    strategy = LlmDecisionStrategy(provider)

    with pytest.raises(DecisionError, match="mission brief generation failed: cli boom"):
        strategy.build_brief("Implement the LLM decision loop")


def test_build_bundle_stream_yields_role_events_and_final_bundle() -> None:
    provider = FakeProvider(
        [
            json.dumps(
                {
                    "summary": "Keep the mission bounded.",
                    "recommendation": "Freeze one strategic direction.",
                    "position": "Do not widen the ask.",
                    "proposal": "Carry one mission statement downstream.",
                    "implementation_path": ["State the mission", "Preserve it downstream"],
                    "critical_analysis": "Vague strategy creates fake alignment.",
                    "convergence_advice": "Lock strategy before product work.",
                    "evidence": ["raw_request"],
                    "risks": ["mission drift"],
                }
            ),
            json.dumps(
                {
                    "summary": "Make the user value explicit.",
                    "recommendation": "Name the first beneficiary and value.",
                    "position": "User value must stay visible.",
                    "proposal": "Anchor the slice to one user-facing outcome.",
                    "implementation_path": ["Name target user", "Name value promise"],
                    "critical_analysis": "Feature lists hide value.",
                    "convergence_advice": "Carry value into product approval.",
                    "evidence": ["user_value"],
                    "risks": ["value ambiguity"],
                }
            ),
            json.dumps(
                {
                    "summary": "Lock constraints and non-goals.",
                    "recommendation": "Keep risk and scope boundaries explicit.",
                    "position": "Non-goals must be named early.",
                    "proposal": "Carry hard constraints into product convergence.",
                    "implementation_path": ["List constraints", "List non-goals"],
                    "critical_analysis": "Hidden constraints create drift.",
                    "convergence_advice": "Keep later layers inside the frame.",
                    "evidence": ["constraints"],
                    "risks": ["scope leakage"],
                }
            ),
            json.dumps(
                {
                    "summary": "Synthesize one stable strategic intent.",
                    "recommendation": "Preserve the same goal through product convergence.",
                    "position": "One mission, one approved direction.",
                    "proposal": "Lock the first approved slice around a real value promise.",
                    "implementation_path": ["Merge strategic views", "Hand off to product"],
                    "critical_analysis": "Unstable strategy poisons later layers.",
                    "convergence_advice": "Escalate scope changes instead of absorbing them.",
                    "goal": "Implement the LLM decision loop",
                    "mission_intent": "Turn one bounded coding ask into an approval-ready plan.",
                    "target_users": ["operator"],
                    "user_value": "Get a reviewable decision bundle without fake mocks.",
                    "success_criteria": ["strategic intent stays explicit"],
                    "risk_budget": ["bounded first slice only"],
                    "non_goals": ["platform rewrite"],
                    "hard_constraints": ["two_stage_human_approval"],
                    "evidence": ["raw_request", "constraints"],
                    "risks": ["strategic drift"],
                }
            ),
            json.dumps(
                {
                    "goal": "Implement the LLM decision loop",
                    "constraints": ["tests_required", "json_only"],
                    "deliverables": ["mission brief", "viewpoint cards", "option memo"],
                    "acceptance_criteria": ["decision output is structured"],
                    "coding_profile": {
                        "language": "python",
                        "runtime": "3.11",
                    },
                }
            ),
            json.dumps(
                {
                    "summary": "Bound the slice.",
                    "recommendation": "Start with contracts.",
                    "position": "Keep it small.",
                    "proposal": "Ship the minimum spine.",
                    "implementation_path": ["Define contracts", "Implement provider"],
                    "critical_analysis": "Big rewrites are noise.",
                    "convergence_advice": "Approve the smallest slice.",
                    "evidence": ["raw_request", "constraints"],
                    "risks": ["scope drift"],
                },
                indent=2,
            ),
            json.dumps(
                {
                    "summary": "Stay typed.",
                    "recommendation": "Use conservative Python boundaries.",
                    "position": "Typed modules win.",
                    "proposal": "Keep provider and strategy separate.",
                    "implementation_path": ["Model outputs", "Validate JSON"],
                    "critical_analysis": "Skipping types leaks bugs.",
                    "convergence_advice": "Keep interfaces explicit.",
                    "evidence": ["coding_profile"],
                    "risks": ["typing drift"],
                },
                indent=2,
            ),
            json.dumps(
                {
                    "summary": "Leave room for growth.",
                    "recommendation": "Keep extension seams at module boundaries.",
                    "position": "Future hooks, not future code.",
                    "proposal": "Keep adapters swappable.",
                    "implementation_path": ["Stabilize contract", "Add hooks later"],
                    "critical_analysis": "Speculative code expands scope.",
                    "convergence_advice": "Document seams only.",
                    "evidence": ["deliverables"],
                    "risks": ["future coupling"],
                },
                indent=2,
            ),
            json.dumps(
                {
                    "summary": "Expose merge risks early.",
                    "recommendation": "Lock ownership and JSON contracts.",
                    "position": "Unclear ownership is a blocker.",
                    "proposal": "Validate every role output.",
                    "implementation_path": ["Name risks", "Reject invalid payloads"],
                    "critical_analysis": "Hidden coupling will break later.",
                    "convergence_advice": "Review critic output before execution.",
                    "evidence": ["prior cards", "owned paths"],
                    "risks": ["merge hazards", "contract leaks"],
                },
                indent=2,
            ),
            json.dumps(
                {
                    "recommended_option": "llm_decision_slice",
                    "rationale": "It keeps the loop real and bounded.",
                    "risks": ["cli timeout", "json drift"],
                    "modules": ["decision", "llm"],
                    "rejected_options": ["rule_only_fallback"],
                },
                indent=2,
            ),
        ]
    )
    strategy = LlmDecisionStrategy(provider)

    async def collect_stream() -> list[object]:
        items: list[object] = []
        async for item in strategy.build_bundle_stream("Implement the LLM decision loop"):
            items.append(item)
        return items

    items = asyncio.run(collect_stream())

    status_events = [
        item
        for item in items
        if isinstance(item, dict) and "status" in item
    ]
    assert status_events == [
        {"role": "Product Strategist", "status": "starting"},
        {"role": "Product Strategist", "status": "completed"},
        {"role": "JTBD Analyst", "status": "starting"},
        {"role": "JTBD Analyst", "status": "completed"},
        {"role": "UX-Flow Designer", "status": "starting"},
        {"role": "UX-Flow Designer", "status": "completed"},
        {"role": "Business-Risk Analyst", "status": "starting"},
        {"role": "Business-Risk Analyst", "status": "completed"},
        {"role": "Product Integrator", "status": "starting"},
        {"role": "Product Integrator", "status": "completed"},
    ]
    assert any(
        isinstance(item, dict)
        and item.get("role") == "Product Strategist"
        and '"summary": "Bound the slice."' in item.get("content", "")
        for item in items
    )
    assert any(
        isinstance(item, dict)
        and item.get("role") == "Product Integrator"
        and '"recommended_option": "llm_decision_slice"' in item.get("content", "")
        for item in items
    )
    bundle = items[-1]
    assert isinstance(bundle, DecisionBundle)
    assert bundle.strategic_intent.goal == "Implement the LLM decision loop"
    assert bundle.option_memo.recommended_option == "llm_decision_slice"
    assert bundle.product_document.recommended_option == "llm_decision_slice"
    assert bundle.product_document.product_narrative
    assert len(bundle.product_document.user_stories) == 3
    assert bundle.product_document.viewpoints
    assert tuple(card.role for card in bundle.cards) == (
        ViewpointRole.PRODUCT_STRATEGIST,
        ViewpointRole.JTBD_ANALYST,
        ViewpointRole.UX_FLOW_DESIGNER,
        ViewpointRole.BUSINESS_RISK_ANALYST,
    )
    assert len(provider.calls) == 10


def test_decide_requires_all_four_viewpoint_roles() -> None:
    provider = FakeProvider([])
    strategy = LlmDecisionStrategy(provider)
    brief = MissionBrief(
        goal="Implement the LLM decision loop",
        constraints=("tests_required",),
        deliverables=("option memo",),
        acceptance_criteria=("structured outputs",),
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    with pytest.raises(DecisionError, match="business_risk_analyst"):
        strategy.decide(brief, _build_cards()[:3])


def _build_cards() -> tuple[ViewpointCard, ...]:
    return (
        ViewpointCard(
            role=ViewpointRole.PRODUCT_STRATEGIST,
            summary="Bound scope.",
            recommendation="Start with the first slice.",
        ),
        ViewpointCard(
            role=ViewpointRole.JTBD_ANALYST,
            summary="Keep typing strict.",
            recommendation="Use explicit Python boundaries.",
        ),
        ViewpointCard(
            role=ViewpointRole.UX_FLOW_DESIGNER,
            summary="Keep future seams visible.",
            recommendation="Document extension hooks only.",
        ),
        ViewpointCard(
            role=ViewpointRole.BUSINESS_RISK_ANALYST,
            summary="Name the risks.",
            recommendation="Validate contracts early.",
        ),
    )
