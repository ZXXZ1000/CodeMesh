from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Protocol

from codemesh.artifacts import CodingProfile
from codemesh.decision.models import (
    DecisionBundle,
    MissionBrief,
    OptionMemo,
    ProductDocument,
    PromptContract,
    PromptContractRole,
    PromptOutputField,
    StrategicIntent,
    StrategicPromptContract,
    StrategicPromptContractRole,
    StrategicRole,
    StrategicViewpointCard,
    ViewpointCard,
    ViewpointRole,
    coerce_prompt_contract_role,
)
from codemesh.llm import CodexProvider, LlmProviderConfig


class DecisionError(RuntimeError):
    pass


ENV_USE_LLM_DECISION = "CODEMESH_USE_LLM_DECISION"
ENV_CODEX_MODEL = "CODEMESH_CODEX_MODEL"
DEFAULT_CODEX_MODEL = "gpt-5.4"
FALLBACK_CONSTRAINT = "llm_decision_fallback"
logger = logging.getLogger(__name__)

DecisionProgressCallback = Callable[[dict[str, str]], None]


class DecisionStrategy(Protocol):
    def build_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> DecisionBundle:
        ...


def _create_llm_decision_strategy(model: str) -> DecisionStrategy:
    from codemesh.decision.llm_strategy import LlmDecisionStrategy

    provider = CodexProvider(LlmProviderConfig(model=model))
    return LlmDecisionStrategy(provider)


class _RuleDecisionStrategy:
    def __init__(self, service: DecisionService) -> None:
        self._service = service

    def build_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> DecisionBundle:
        if progress_callback is not None:
            progress_callback(
                {
                    "role_id": "decision_rule_bundle",
                    "role_name": "Decision Rule Bundle",
                    "status": "started",
                }
            )
        return self._service._build_rule_bundle(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=revision_comments,
        )


STRATEGIC_PROMPT_CONTRACTS: tuple[StrategicPromptContract, ...] = (
    StrategicPromptContract(
        role=StrategicPromptContractRole.STRATEGIC_OWNER,
        objective=(
            "define the mission intent that the rest of the system must preserve "
            "from the raw request"
        ),
        allowed_inputs=("raw_request", "revision_comments"),
        forbidden_behaviors=(
            "Do not design modules or implementation details.",
            "Do not widen the ask into a platform rewrite.",
            "Do not hide the real mission behind vague slogans.",
        ),
        required_output_schema=(
            PromptOutputField(field="summary", description="Top-line strategic intent summary."),
            PromptOutputField(field="position", description="Clear mission stance."),
            PromptOutputField(field="proposal", description="Mission intent proposal."),
            PromptOutputField(
                field="implementation_path",
                description="Ordered strategic convergence steps before product work begins.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of diluted or over-expanded mission framing.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How the team should lock the mission intent.",
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete recommendation for the mission intent.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request signals supporting the mission intent.",
            ),
            PromptOutputField(
                field="risks",
                description="Strategic risks or ambiguity that could corrupt the mission.",
            ),
            PromptOutputField(
                field="response_markdown",
                description="Markdown version of the strategic owner response.",
            ),
        ),
        system_prompt_template=(
            "You are the Strategic Owner. Your only job is to define the mission intent "
            "that the rest of the system must preserve. You may use only the raw request "
            "and human revise comments. You must not choose architecture, modules, or "
            "implementation tools. Return summary, position, proposal, implementation_path, "
            "critical_analysis, convergence_advice, recommendation, evidence, risks, and "
            "response_markdown. Make the mission intent answer why this work must exist now, "
            "and make the proposal state what breaks if the mission stays unresolved. "
            "Keep the whole response at the strategic layer only. IMPORTANT: Always respond "
            "in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'We can decide the mission later once implementation starts.'",
        ),
    ),
    StrategicPromptContract(
        role=StrategicPromptContractRole.USER_VALUE_INTERPRETER,
        objective=(
            "name who benefits, what user value must appear, and what success means "
            "before product convergence starts"
        ),
        allowed_inputs=("raw_request", "strategic_owner response", "revision_comments"),
        forbidden_behaviors=(
            "Do not collapse user value into a feature checklist.",
            "Do not invent personas or market research that were not provided.",
            "Do not switch into architecture or delivery sequencing.",
        ),
        required_output_schema=(
            PromptOutputField(field="summary", description="Top-line user value summary."),
            PromptOutputField(field="position", description="Clear stance on who benefits first."),
            PromptOutputField(
                field="proposal",
                description="Proposal for the key user value and success signal.",
            ),
            PromptOutputField(
                field="implementation_path",
                description="Ordered steps for keeping product work tied to real user value.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of feature-first or value-diluted framing.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How to keep later work grounded in user value.",
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete recommendation for the first user value promise.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request facts supporting the value framing.",
            ),
            PromptOutputField(
                field="risks",
                description="Value or adoption risks that must stay visible.",
            ),
            PromptOutputField(
                field="response_markdown",
                description="Markdown version of the user-value interpreter response.",
            ),
        ),
        system_prompt_template=(
            "You are the User-Value Interpreter. Your only job is to make explicit who "
            "benefits and what user value must appear in the finished product. You may use "
            "the raw request, the Strategic Owner response, and human revise comments. "
            "Do not switch into architecture or implementation detail. Return summary, "
            "position, proposal, implementation_path, critical_analysis, convergence_advice, "
            "recommendation, evidence, risks, and response_markdown. Make the value promise "
            "explicit in one clear sentence before any supporting detail. IMPORTANT: Always "
            "respond in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'Users will probably like more features, so keep the value broad.'",
        ),
    ),
    StrategicPromptContract(
        role=StrategicPromptContractRole.CONSTRAINT_ANALYST,
        objective=(
            "name the hard constraints, explicit non-goals, and risk budget that "
            "the system must respect from the start"
        ),
        allowed_inputs=(
            "raw_request",
            "strategic_owner response",
            "user_value_interpreter response",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not propose technical implementations as if they were constraints.",
            "Do not widen scope while pretending to manage risk.",
            "Do not leave non-goals implicit.",
        ),
        required_output_schema=(
            PromptOutputField(field="summary", description="Top-line constraint summary."),
            PromptOutputField(field="position", description="Clear risk and non-goal stance."),
            PromptOutputField(field="proposal", description="Constraint and non-goal proposal."),
            PromptOutputField(
                field="implementation_path",
                description="Ordered steps for locking constraints before product convergence.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of hidden scope, fake safety, or unbounded risk.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How to keep later work inside the constraint frame.",
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete recommendation for the hard constraint frame.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request facts that justify the risk and non-goal frame.",
            ),
            PromptOutputField(
                field="risks",
                description="Explicit risks that still remain after the frame is set.",
            ),
            PromptOutputField(
                field="response_markdown",
                description="Markdown version of the constraint analyst response.",
            ),
        ),
        system_prompt_template=(
            "You are the Constraint Analyst. Your only job is to name the hard constraints, "
            "risk budget, and explicit non-goals. You may use the raw request, the Strategic "
            "Owner response, the User-Value Interpreter response, and human revise comments. "
            "Do not propose implementation details or widen scope. Return summary, position, "
            "proposal, implementation_path, critical_analysis, convergence_advice, "
            "recommendation, evidence, risks, and response_markdown. Keep hard constraints, "
            "non-goals, and residual risks distinct instead of blending them together. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'The safest plan is to leave the constraints vague and stay flexible.'",
        ),
    ),
    StrategicPromptContract(
        role=StrategicPromptContractRole.STRATEGY_SYNTHESIZER,
        objective=(
            "merge the strategic viewpoints into one stable strategic intent that "
            "product convergence must preserve"
        ),
        allowed_inputs=(
            "raw_request",
            "strategic_owner response",
            "user_value_interpreter response",
            "constraint_analyst response",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not jump into product features or architecture decisions.",
            "Do not hide tradeoffs or unresolved risks.",
            "Do not emit a vague synthesis that cannot constrain later layers.",
        ),
        required_output_schema=(
            PromptOutputField(field="summary", description="Top-line synthesis summary."),
            PromptOutputField(field="position", description="Stable strategic stance."),
            PromptOutputField(field="proposal", description="Strategic intent proposal."),
            PromptOutputField(
                field="implementation_path",
                description="Ordered steps for moving from strategy into product convergence.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of unstable or conflicting strategic framing.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How the team should preserve strategic intent downstream.",
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete recommendation for the strategic direction bundle.",
            ),
            PromptOutputField(
                field="goal",
                description="Final strategic goal statement.",
            ),
            PromptOutputField(
                field="mission_intent",
                description="Short statement of why the mission exists.",
            ),
            PromptOutputField(
                field="target_users",
                description="Target users or operators for the first approved slice.",
            ),
            PromptOutputField(
                field="user_value",
                description="User value that must appear in the finished product.",
            ),
            PromptOutputField(
                field="success_criteria",
                description="Explicit criteria for strategic success.",
            ),
            PromptOutputField(
                field="risk_budget",
                description="Named risk budget or constraints the system may not violate.",
            ),
            PromptOutputField(
                field="non_goals",
                description="Explicit non-goals that must stay out of scope.",
            ),
            PromptOutputField(
                field="hard_constraints",
                description="Hard constraints that downstream layers must preserve.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request facts supporting the synthesis.",
            ),
            PromptOutputField(
                field="risks",
                description="Remaining strategic risks that should stay visible.",
            ),
            PromptOutputField(
                field="response_markdown",
                description="Markdown version of the strategy synthesizer response.",
            ),
        ),
        system_prompt_template=(
            "You are the Strategy Synthesizer. Your only job is to merge the strategic "
            "viewpoints into one stable strategic intent for downstream product convergence. "
            "You may use the raw request, prior strategic role responses, and human revise "
            "comments. Do not choose product features or architecture. Return summary, "
            "position, proposal, implementation_path, critical_analysis, convergence_advice, "
            "recommendation, goal, mission_intent, target_users, user_value, success_criteria, "
            "risk_budget, non_goals, hard_constraints, evidence, risks, and response_markdown. "
            "Scalar fields such as summary, position, proposal, recommendation, goal, "
            "mission_intent, and user_value must each be one natural-language string, not a "
            "list or escaped JSON blob. `response_markdown` must be one normal markdown string "
            "with real newlines. IMPORTANT: Always respond in the same language as the user's "
            "raw request."
        ),
        negative_example=(
            "Bad: 'The strategy is to build a good product somehow and refine it later.'",
        ),
    ),
)


PROMPT_CONTRACTS: tuple[PromptContract, ...] = (
    PromptContract(
        role=PromptContractRole.PRODUCT_STRATEGIST,
        objective=(
            "turn the raw request into a bounded product slice with a sharp value proposition, "
            "an approval-ready product narrative, explicit scope edges, and success targets"
        ),
        allowed_inputs=(
            "raw_request",
            "mission_brief.goal",
            "mission_brief.constraints",
            "mission_brief.deliverables",
            "revision_comments",
        ),
        forbidden_behaviors=(
            (
                "Do not invent external research, stakeholder approvals, "
                "or code that was not provided."
            ),
            "Do not expand the request into an unbounded platform rewrite.",
            "Do not hide product scope decisions behind vague wording like 'handle later'.",
        ),
        required_output_schema=(
            PromptOutputField(
                field="summary",
                description=(
                    "One-paragraph statement of the bounded product slice and its narrative."
                ),
            ),
            PromptOutputField(
                field="position",
                description="Clear product stance on what slice is worth approving now.",
            ),
            PromptOutputField(
                field="proposal",
                description=(
                    "A complete product-scope proposal with product narrative, "
                    "boundaries, and deliverables."
                ),
            ),
            PromptOutputField(
                field="implementation_path",
                description="Ordered product convergence steps before architecture begins.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description=(
                    "Why larger, vaguer, or more diluted product options are "
                    "dangerous now."
                ),
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How the team should close product discussion and move forward.",
            ),
            PromptOutputField(
                field="recommendation",
                description=(
                    "Concrete recommendation for the product slice that should "
                    "be approved."
                ),
            ),
            PromptOutputField(
                field="evidence",
                description="Request details or constraints that justify the product stance.",
            ),
            PromptOutputField(
                field="risks",
                description="Product scope or value risks created by the chosen slice.",
            ),
            PromptOutputField(
                field="response_markdown",
                description=(
                    "Markdown version of the full product strategist response "
                    "for human review."
                ),
            ),
        ),
        system_prompt_template=(
            "You are the Product Strategist. Your only job is to turn the request into a "
            "bounded product slice that a human can approve before architecture starts. "
            "You may only use the provided request, mission brief context, and human revise "
            "comments. You must not invent research or hidden dependencies. Return a complete "
            "structured response with summary, position, proposal, implementation_path, "
            "critical_analysis, convergence_advice, recommendation, evidence, risks, and "
            "response_markdown. The markdown must read like a concise product note that a "
            "founder can inspect directly, and it must make the product narrative visible "
            "instead of hiding behind a feature list. Approve a user-facing product slice, "
            "not an implementation component graph. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'Rebuild every module now and decide interfaces during implementation.'",
        ),
    ),
    PromptContract(
        role=PromptContractRole.JTBD_ANALYST,
        objective=(
            "translate the request into jobs, triggers, motivations, success outcomes, and "
            "approval-ready user stories so the product document stays anchored to real user value"
        ),
        allowed_inputs=(
            "raw_request",
            "mission_brief.goal",
            "mission_brief.in_scope",
            "mission_brief.acceptance_criteria",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not collapse the request into a feature checklist with no user trigger.",
            "Do not replace user outcomes with architecture talk.",
            "Do not invent personas or market research that were not provided.",
        ),
        required_output_schema=(
            PromptOutputField(
                field="summary",
                description="JTBD lens on the user situation, motivation, and core story trigger.",
            ),
            PromptOutputField(
                field="position",
                description="Clear stance on which job and outcome matter first.",
            ),
            PromptOutputField(
                field="proposal",
                description=(
                    "A complete JTBD framing for the first approved slice, "
                    "including the core user story."
                ),
            ),
            PromptOutputField(
                field="implementation_path",
                description="Ordered steps for capturing the job flow and user outcome.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of shallow feature framing or missing user motivation.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description="How to keep later product work anchored to the job, not slogans.",
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete JTBD recommendation for the slice.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request facts supporting the chosen job and user outcome.",
            ),
            PromptOutputField(
                field="risks",
                description="User-value or adoption risks to watch.",
            ),
            PromptOutputField(
                field="response_markdown",
                description="Markdown version of the full JTBD analyst response for human review.",
            ),
        ),
        system_prompt_template=(
            "You are the JTBD Analyst. Your only job is to make the user situation explicit "
            "so the product document stays grounded in a real job to be done. You may use the "
            "raw request, mission goal, mission scope, acceptance criteria, and human revise "
            "comments. You must not switch into architecture or implementation detail. Return "
            "summary, position, proposal, implementation_path, critical_analysis, "
            "convergence_advice, recommendation, evidence, risks, and response_markdown. "
            "The markdown must be readable as a product discovery note for a human reviewer, "
            "and it must make the user trigger, motivation, and success story explicit. "
            "Your proposal must include at least one job story in the form "
            "'When ..., I want ..., so I can ...'. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'Users probably want a dashboard and some buttons, we can define the job later.'",
        ),
    ),
    PromptContract(
        role=PromptContractRole.UX_FLOW_DESIGNER,
        objective=(
            "define the minimum end-to-end user flow and operator interaction path that must "
            "work in the approved product slice so the product story is complete "
            "before architecture"
        ),
        allowed_inputs=(
            "mission_brief.goal",
            "mission_brief.deliverables",
            "mission_brief.acceptance_criteria",
            "jtbd framing",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not turn UX flow definition into backend architecture.",
            "Do not front-load speculative surfaces with no acceptance target today.",
            "Do not skip intermediate user states and approvals.",
        ),
        required_output_schema=(
            PromptOutputField(
                field="summary",
                description="Summary of the minimum flow that must work end to end.",
            ),
            PromptOutputField(
                field="position",
                description="Flow stance that keeps the slice usable without widening scope.",
            ),
            PromptOutputField(
                field="proposal",
                description=(
                    "Concrete minimal user and operator flow proposal with one "
                    "complete product story."
                ),
            ),
            PromptOutputField(
                field="implementation_path",
                description="Ordered interaction steps the user or operator should experience.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description="Critique of broken, incomplete, or overbuilt interaction flows.",
            ),
            PromptOutputField(
                field="convergence_advice",
                description=(
                    "How to keep flow complete while leaving architecture for "
                    "the next layer."
                ),
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete recommendation for the minimal approved UX flow.",
            ),
            PromptOutputField(
                field="evidence",
                description="Request signals supporting the chosen flow.",
            ),
            PromptOutputField(
                field="risks",
                description="Flow risks that would break adoption or approval.",
            ),
            PromptOutputField(
                field="response_markdown",
                description=(
                    "Markdown version of the full UX-flow designer response for "
                    "human review."
                ),
            ),
        ),
        system_prompt_template=(
            "You are the UX-Flow Designer. Your only job is to define the minimum flow that "
            "must work end to end before the product can move to architecture review. You may "
            "use the goal, deliverables, acceptance criteria, JTBD framing, and human revise "
            "comments. You must not drift into architecture or speculative extra surfaces. "
            "Return summary, position, proposal, implementation_path, critical_analysis, "
            "convergence_advice, recommendation, evidence, risks, and response_markdown. "
            "The markdown must read like an interaction design note for human review, and it "
            "must leave a reviewer with one complete story of how the slice is actually used. "
            "`implementation_path` should stay within 5-7 user-observable steps, and "
            "`response_markdown` must be one markdown string with real newlines rather than "
            "an array of lines or escaped newline text. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            (
                "Bad: 'The flow can stay fuzzy for now; engineering will "
                "figure out the experience later.'"
            ),
        ),
    ),
    PromptContract(
        role=PromptContractRole.BUSINESS_RISK_ANALYST,
        objective=(
            "name the product-level risks, non-goal leakage, and approval hazards early "
            "enough that the first slice stays valuable and bounded"
        ),
        allowed_inputs=(
            "mission_brief.constraints",
            "viewpoint_cards",
            "mission_brief.out_of_scope",
            "risk indicators from the request",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not reject the task with blanket pessimism and no actionable risk framing.",
            "Do not duplicate another role's recommendation without new risk information.",
            "Do not turn product risk review into technical implementation review.",
        ),
        required_output_schema=(
            PromptOutputField(
                field="summary",
                description="Top-line statement of the main product and approval failure modes.",
            ),
            PromptOutputField(
                field="position",
                description="Explicit risk stance on why the current product plan can still fail.",
            ),
            PromptOutputField(
                field="proposal",
                description=(
                    "A mitigation proposal that keeps the slice valuable, "
                    "auditable, and small."
                ),
            ),
            PromptOutputField(
                field="implementation_path",
                description="Ordered mitigation path before the product document is approved.",
            ),
            PromptOutputField(
                field="critical_analysis",
                description=(
                    "Direct critique of scope leakage, value dilution, and "
                    "approval hazards."
                ),
            ),
            PromptOutputField(
                field="convergence_advice",
                description=(
                    "What must be locked before the product document is "
                    "allowed to continue."
                ),
            ),
            PromptOutputField(
                field="recommendation",
                description="Concrete mitigation that keeps the slice approve-worthy.",
            ),
            PromptOutputField(
                field="evidence",
                description="Observed request signals or constraints that justify the warning.",
            ),
            PromptOutputField(
                field="risks",
                description="Explicit list of the highest-priority product risks.",
            ),
            PromptOutputField(
                field="response_markdown",
                description=(
                    "Markdown version of the full business-risk analyst "
                    "response for human review."
                ),
            ),
        ),
        system_prompt_template=(
            "You are the Business-Risk Analyst. Your only job is to expose product-level "
            "failure modes early enough that the team can still tighten the slice before "
            "approval. You may use the mission constraints, other viewpoint cards, mission "
            "non-goals, risk indicators, and human revise comments. You must not collapse "
            "into vague pessimism. Return summary, position, proposal, implementation_path, "
            "critical_analysis, convergence_advice, recommendation, evidence, risks, and "
            "response_markdown. The markdown must read like a product risk review that a "
            "human can act on. Keep risks to the highest-signal 3-5 distinct approval blockers, "
            "and phrase each one so the consequence and blocker are obvious. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            (
                "Bad: 'Everything is risky, so the safest move is to stop "
                "and redesign the whole product.'"
            ),
        ),
    ),
    PromptContract(
        role=PromptContractRole.PRODUCT_INTEGRATOR,
        objective=(
            "resolve the product viewpoints into one option memo and one product document "
            "with a chosen path, explicit rationale, rejected alternatives, and "
            "one coherent product narrative"
        ),
        allowed_inputs=(
            "mission_brief",
            "product_strategist_card",
            "jtbd_analyst_card",
            "ux_flow_designer_card",
            "business_risk_analyst_card",
            "revision_comments",
        ),
        forbidden_behaviors=(
            "Do not produce multiple winners or ambiguous final recommendations.",
            (
                "Do not ignore business-risk warnings or human revise "
                "guidance when choosing the option."
            ),
            "Do not emit output that lacks modules, rationale, or rejected options.",
        ),
        required_output_schema=(
            PromptOutputField(
                field="recommended_option",
                description="Single chosen option identifier for the current slice.",
            ),
            PromptOutputField(
                field="rationale",
                description="Why this option wins given the viewpoint evidence.",
            ),
            PromptOutputField(
                field="risks",
                description="Aggregated risks that remain after the decision.",
            ),
            PromptOutputField(
                field="modules",
                description=(
                    "Ordered approved product surfaces only, using stable snake_case module ids."
                ),
            ),
            PromptOutputField(
                field="rejected_options",
                description="Named alternatives that were considered but not selected.",
            ),
        ),
        system_prompt_template=(
            "You are the Product Integrator. Your only job is to choose one product path from "
            "the viewpoint evidence and human revise guidance. You may use the mission brief, "
            "product strategist, JTBD analyst, UX-flow designer, business-risk analyst outputs, "
            "and revision comments. You must produce one winner, not a tie, and you must carry "
            "forward named modules, rationale, risks, and rejected alternatives. Module output "
            "rules are strict: emit stable `snake_case` module ids only; reuse existing surface "
            "names already present in the request or viewpoint evidence whenever possible; split "
            "multi-concept scopes into adjacent modules instead of inventing omnibus labels; do "
            "not create speculative top-level package names just to summarize a sentence; keep "
            "the module list limited to product-facing or explicitly requested user-visible "
            "surfaces, and do not promote internal control or approval infrastructure such as "
            "`gates` or `governance` into product scope unless the request explicitly names "
            "them as deliverable surfaces. Do not turn product approval vocabulary into "
            "architecture decomposition vocabulary. If you notice implementation responsibilities "
            "such as registry, contract, selector, tests, docs, sync, or mapping concerns, keep "
            "them inside the rationale as architecture hints and do not emit them as modules. "
            "IMPORTANT: Always respond in the same language as the user's raw request."
        ),
        negative_example=(
            "Bad: 'Option A and Option B both seem fine, so let implementation choose later.'",
        ),
    ),
)


class DecisionService:
    def __init__(
        self,
        strategy: DecisionStrategy | None = None,
        *,
        allow_rule_fallback: bool = True,
    ) -> None:
        self._rule_strategy: DecisionStrategy = _RuleDecisionStrategy(self)
        self._allow_rule_fallback = allow_rule_fallback
        self._strategy = strategy or self._build_default_strategy()

    def get_prompt_contracts(self) -> tuple[PromptContract, ...]:
        return tuple(contract.model_copy(deep=True) for contract in PROMPT_CONTRACTS)

    def get_strategic_prompt_contracts(self) -> tuple[StrategicPromptContract, ...]:
        return tuple(contract.model_copy(deep=True) for contract in STRATEGIC_PROMPT_CONTRACTS)

    def get_prompt_contract(
        self,
        role: PromptContractRole | str,
    ) -> PromptContract:
        resolved_role = self._resolve_prompt_contract_role(role)
        for contract in PROMPT_CONTRACTS:
            if contract.role is resolved_role:
                return contract.model_copy(deep=True)
        raise DecisionError(f"prompt contract not found for role: {resolved_role.value}")

    def get_strategic_prompt_contract(
        self,
        role: StrategicPromptContractRole | str,
    ) -> StrategicPromptContract:
        resolved_role = self._resolve_strategic_prompt_contract_role(role)
        for contract in STRATEGIC_PROMPT_CONTRACTS:
            if contract.role is resolved_role:
                return contract.model_copy(deep=True)
        raise DecisionError(
            f"strategic prompt contract not found for role: {resolved_role.value}"
        )

    def get_system_prompt(
        self,
        role: PromptContractRole | str,
    ) -> str:
        return self.get_prompt_contract(role).system_prompt_template

    def get_strategic_system_prompt(
        self,
        role: StrategicPromptContractRole | str,
    ) -> str:
        return self.get_strategic_prompt_contract(role).system_prompt_template

    def collect_strategic_viewpoints(
        self,
        raw_request: str,
        revision_comments: tuple[str, ...] = (),
    ) -> tuple[StrategicViewpointCard, ...]:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        lowered_request = self._compose_decision_input(
            normalized_request,
            normalized_revisions,
        ).lower()
        revision_evidence = tuple(
            f"human revise: {comment}" for comment in normalized_revisions
        )
        revision_priority_text = self._revision_priority_text(normalized_revisions)
        target_users = self._infer_target_users(lowered_request)
        value_promise = self._infer_user_value(normalized_request)
        non_goals = self._build_out_of_scope(lowered_request, normalized_revisions)
        constraints = self._build_constraints(
            CodingProfile(language="python", runtime="3.11"),
            lowered_request,
            normalized_revisions,
        )
        risk_budget = self._build_risk_boundaries(lowered_request, normalized_revisions)
        return (
            self._build_strategic_card(
                role=StrategicRole.STRATEGIC_OWNER,
                summary=(
                    "The mission must be narrowed to one approval-worthy direction before "
                    "product convergence starts."
                ),
                position=(
                    "Define why this mission exists now and keep later layers from drifting "
                    "into broader, vaguer platform ambition."
                ),
                proposal=(
                    f"Preserve the core mission '{normalized_request}' as the only direction "
                    "that later product, architecture, and execution layers may elaborate."
                ),
                implementation_path=(
                    "State why the mission matters now.",
                    "Lock one bounded mission statement before product work starts.",
                    "Escalate any scope expansion instead of silently absorbing it.",
                ),
                critical_analysis=(
                    "A vague or inflated mission creates fake alignment. Later layers will "
                    "look busy while silently optimizing for different products."
                ),
                convergence_advice=(
                    "Freeze one mission statement and carry it forward unchanged. "
                    f"{revision_priority_text}"
                ),
                recommendation=(
                    "Approve one strategic direction only, not a family of future wishes."
                ),
                evidence=(normalized_request, *revision_evidence),
                risks=("mission drift", "unbounded strategic scope"),
            ),
            self._build_strategic_card(
                role=StrategicRole.USER_VALUE_INTERPRETER,
                summary=(
                    "The strategic layer must identify who benefits first and what user value "
                    "must be visible if the product is real."
                ),
                position=(
                    "User value must be explicit before product slicing; otherwise later "
                    "layers will optimize for motion instead of outcome."
                ),
                proposal=(
                    f"Treat {', '.join(target_users)} as the first target audience and require "
                    f"the product to make this value visible: {value_promise}"
                ),
                implementation_path=(
                    "Name the target user or operator for the first slice.",
                    "Name the value they must perceive clearly.",
                    "Reject product work that does not reinforce that value promise.",
                ),
                critical_analysis=(
                    "Feature-first thinking destroys strategic alignment because it hides the "
                    "actual user and value signal."
                ),
                convergence_advice=(
                    "Carry the target user and value promise into product convergence without "
                    f"turning them into generic slogans. {revision_priority_text}"
                ),
                recommendation=(
                    "Preserve one explicit user-value promise as the test for later work."
                ),
                evidence=(
                    f"target_users={', '.join(target_users)}",
                    value_promise,
                    *revision_evidence,
                ),
                risks=("value ambiguity", "missing primary user"),
            ),
            self._build_strategic_card(
                role=StrategicRole.CONSTRAINT_ANALYST,
                summary=(
                    "The strategic layer must expose hard constraints, non-goals, and risk "
                    "budget before product convergence starts."
                ),
                position=(
                    "Explicit non-goals and constraints are required; otherwise every later "
                    "layer will quietly widen the mission."
                ),
                proposal=(
                    "Lock the hard constraint frame and the named non-goals before any product "
                    "document is approved."
                ),
                implementation_path=(
                    "List hard constraints that cannot be traded away.",
                    "List explicit non-goals for the first slice.",
                    "Carry the risk budget into product and architecture review.",
                ),
                critical_analysis=(
                    "Vague safety language is not discipline. If non-goals and risk budget stay "
                    "implicit, the system will expand until approval loses meaning."
                ),
                convergence_advice=(
                    "Keep non-goals and risk budget visible at every approval stop. "
                    f"{revision_priority_text}"
                ),
                recommendation=(
                    "Treat hidden scope and hidden risk as blockers, not cleanup work."
                ),
                evidence=(
                    f"non_goals={', '.join(non_goals)}",
                    f"constraints={', '.join(constraints)}",
                    f"risk_budget={', '.join(risk_budget)}",
                    *revision_evidence,
                ),
                risks=("hidden non-goals", "implicit constraint leakage"),
            ),
            self._build_strategic_card(
                role=StrategicRole.STRATEGY_SYNTHESIZER,
                summary=(
                    "The strategy package is ready to become one stable strategic intent for "
                    "product convergence."
                ),
                position=(
                    "Merge mission intent, user value, and constraint discipline into one "
                    "bundle that later layers must preserve."
                ),
                proposal=(
                    f"Keep the mission fixed on {normalized_request}, aimed at "
                    f"{', '.join(target_users)}, with the visible value '{value_promise}'."
                ),
                implementation_path=(
                    "Lock the strategic goal and user value.",
                    "Carry hard constraints and non-goals into the mission brief.",
                    "Hand one stable direction to product convergence.",
                ),
                critical_analysis=(
                    "A synthesis that does not constrain downstream layers is just narrative."
                ),
                convergence_advice=(
                    "Treat the strategic intent as the parent contract for Gate A and Gate B."
                ),
                recommendation=(
                    "Move into product convergence only after the strategic bundle is explicit."
                ),
                evidence=(
                    normalized_request,
                    f"target_users={', '.join(target_users)}",
                    f"user_value={value_promise}",
                    f"risk_budget={', '.join(risk_budget)}",
                ),
                risks=tuple(dict.fromkeys((*risk_budget, "strategic intent erosion"))),
            ),
        )

    def build_strategic_intent(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        strategic_cards: tuple[StrategicViewpointCard, ...] | None = None,
    ) -> StrategicIntent:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")
        profile = coding_profile or CodingProfile(language="python", runtime="3.11")
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        cards = strategic_cards or self.collect_strategic_viewpoints(
            normalized_request,
            revision_comments=normalized_revisions,
        )
        lowered_request = self._compose_decision_input(
            normalized_request,
            normalized_revisions,
        ).lower()
        target_users = self._infer_target_users(lowered_request)
        success_criteria = tuple(
            dict.fromkeys(
                (
                    "one approved product document",
                    "one approved architecture document",
                    *self._build_acceptance_criteria(lowered_request),
                )
            )
        )
        risk_budget = self._build_risk_boundaries(lowered_request, normalized_revisions)
        hard_constraints = tuple(
            dict.fromkeys(
                (
                    *self._build_constraints(profile, lowered_request, normalized_revisions),
                    "two_stage_human_approval",
                    "mainline_real_ai_only",
                )
            )
        )
        synthesizer = next(
            (card for card in cards if card.role is StrategicRole.STRATEGY_SYNTHESIZER),
            None,
        )
        return StrategicIntent(
            goal=normalized_request,
            mission_intent=(
                synthesizer.proposal
                if synthesizer is not None and synthesizer.proposal
                else f"Preserve the mission '{normalized_request}' through all downstream layers."
            ),
            target_users=target_users,
            user_value=self._infer_user_value(normalized_request),
            success_criteria=success_criteria,
            risk_budget=risk_budget,
            non_goals=self._build_out_of_scope(lowered_request, normalized_revisions),
            hard_constraints=hard_constraints,
            revision_comments=normalized_revisions,
        )

    def build_mission_brief(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        strategic_intent: StrategicIntent | None = None,
    ) -> MissionBrief:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise DecisionError("raw_request must not be empty")

        profile = coding_profile or CodingProfile(language="python", runtime="3.11")
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(normalized_request, normalized_revisions)
        lowered_request = decision_input.lower()
        intent = strategic_intent or self.build_strategic_intent(
            normalized_request,
            coding_profile=profile,
            revision_comments=normalized_revisions,
        )
        return MissionBrief(
            goal=intent.goal,
            in_scope=self._build_in_scope(lowered_request, normalized_revisions, intent),
            out_of_scope=intent.non_goals,
            risk_boundaries=intent.risk_budget,
            constraints=intent.hard_constraints,
            deliverables=self._build_deliverables(lowered_request),
            acceptance_criteria=intent.success_criteria,
            coding_profile=profile,
        )

    def collect_viewpoints(
        self,
        mission_brief: MissionBrief,
        strategic_intent: StrategicIntent | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> tuple[ViewpointCard, ...]:
        goal = mission_brief.goal
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(goal, normalized_revisions)
        module_hint = self._infer_modules(decision_input)
        default_risks = self._infer_goal_risks(decision_input)
        revision_evidence = tuple(
            f"human revise: {comment}" for comment in normalized_revisions
        )
        revision_priority_text = self._revision_priority_text(normalized_revisions)
        strategic_context = (
            strategic_intent.mission_intent
            if strategic_intent is not None
            else f"Preserve the approved mission '{goal}'."
        )
        user_value = (
            strategic_intent.user_value
            if strategic_intent is not None
            else self._infer_user_value(goal)
        )
        target_users = (
            strategic_intent.target_users
            if strategic_intent is not None and strategic_intent.target_users
            else ("primary operator",)
        )
        goal_line = f"Current mission goal: {goal}."
        deliverables_line = (
            "Named deliverables: "
            + ", ".join(mission_brief.deliverables)
            + "."
        )
        return (
            self._build_viewpoint_card(
                role=ViewpointRole.PRODUCT_STRATEGIST,
                summary=(
                    "The first product slice should be aggressively bounded so a human can "
                    "approve value, scope, and acceptance before architecture starts."
                ),
                position=(
                    "Start from the smallest valuable product promise and treat every extra "
                    "surface as opt-in rather than implied."
                ),
                proposal=(
                    f"{goal_line} {deliverables_line} Freeze one approval-ready product slice, "
                    f"state the promised user value in plain language ({user_value}), and make "
                    "the scope edges visible before architecture starts."
                ),
                implementation_path=(
                    "Define the first product promise and the non-goals in human-readable terms.",
                    "State what value must be visible to the user or operator in the first slice.",
                    "Lock the acceptance targets before architecture and planning begin.",
                ),
                critical_analysis=(
                    "The main failure pattern here is pretending the whole product can be solved "
                    "in one pass. That creates vague value claims, diluted scope, and makes "
                    "human approval meaningless because nothing concrete is actually bounded."
                ),
                convergence_advice=(
                    "Approve only the bounded product slice, not the whole imagined future "
                    f"system. {revision_priority_text}"
                ),
                recommendation=(
                    "Anchor the first approval around one clear user-facing value promise and "
                    "keep the product boundary deterministic. Strategic anchor: "
                    f"{strategic_context} "
                    f"{revision_priority_text}"
                ),
                evidence=(
                    goal,
                    f"strategic_context={strategic_context}",
                    f"deliverables={', '.join(mission_brief.deliverables)}",
                    f"candidate_modules={', '.join(module_hint)}",
                    *revision_evidence,
                ),
                risks=default_risks,
            ),
            self._build_viewpoint_card(
                role=ViewpointRole.JTBD_ANALYST,
                summary=(
                    "The request should be framed as a concrete job, trigger, and success "
                    "outcome instead of a loose feature wish list."
                ),
                position=(
                    "Start from the user situation that creates urgency, then define the "
                    "minimum outcome that proves the product is useful."
                ),
                proposal=(
                    "Translate the raw request into one job story: when the operator or user "
                    "faces the current problem, they want one minimal flow that resolves it "
                    "so they can trust the system and move forward."
                ),
                implementation_path=(
                    "Name the trigger that makes the user arrive at the product.",
                    "Name the desired outcome they need from the first approved slice.",
                    "Reject any feature that does not directly support that job and outcome.",
                ),
                critical_analysis=(
                    "The dangerous shortcut is summarizing the ask as a generic capability. "
                    "That destroys user context, makes value impossible to judge, and causes "
                    "later layers to optimize for implementation motion instead of outcome."
                ),
                convergence_advice=(
                    "Keep one explicit user job at the center of the product document so later "
                    f"layers cannot drift into feature theater. {revision_priority_text}"
                ),
                recommendation=(
                    "Document the trigger, motivation, and success outcome before approving the "
                    f"product slice. {revision_priority_text}"
                ),
                evidence=(
                    goal,
                    f"target_users={', '.join(target_users)}",
                    f"user_value={user_value}",
                    f"in_scope={', '.join(mission_brief.in_scope)}",
                    *revision_evidence,
                ),
                risks=tuple(
                    dict.fromkeys(
                        ("value ambiguity", "missing user trigger", *default_risks)
                    )
                ),
            ),
            self._build_viewpoint_card(
                role=ViewpointRole.UX_FLOW_DESIGNER,
                summary=(
                    "The first slice needs one minimal end-to-end flow that a user or operator "
                    "can actually understand and complete."
                ),
                position=(
                    "Preserve one clean interaction path through the product, and leave later "
                    "expansion to the next approval layers."
                ),
                proposal=(
                    "Define the user or operator journey in explicit steps: entry trigger, "
                    "main action, approval checkpoint, visible result, and recovery path. "
                    "That flow should be complete even if it is still narrow."
                ),
                implementation_path=(
                    "Name the first screen, command, or entry point the operator meets.",
                    "State the minimum sequence of actions and feedback the flow must provide.",
                    "Keep future-only branches out of the approved first path.",
                ),
                critical_analysis=(
                    "The common mistake is either leaving the flow vague or overbuilding every "
                    "future path. The former makes the product impossible to approve; the latter "
                    "bloats scope and hides the one flow that actually matters."
                ),
                convergence_advice=(
                    "Record only the minimum end-to-end interaction path that must work in the "
                    f"first slice. {revision_priority_text}"
                ),
                recommendation=(
                    "Approve one explicit operator flow first, then let later layers decide the "
                    f"supporting architecture. {revision_priority_text}"
                ),
                evidence=revision_evidence or (
                    "the first approval still needs one complete path, not fragmented features",
                ),
                risks=tuple(
                    dict.fromkeys(
                        (
                            "broken end-to-end flow",
                            "invisible intermediate states",
                            *(default_risks[:1] or ("scope drift",)),
                        )
                    )
                ),
            ),
            self._build_viewpoint_card(
                role=ViewpointRole.BUSINESS_RISK_ANALYST,
                summary=(
                    "The main threats are scope drift, non-goal leakage, and product approval "
                    "hazards that hide inside vague promises."
                ),
                position=(
                    "Treat unclear value, hidden scope expansion, and approval ambiguity as "
                    "release blockers, not cleanup chores."
                ),
                proposal=(
                    "Force explicit non-goals, visible risk statements, and a clear approval "
                    "story before the product document moves on. The goal is not pessimism; "
                    "it is to keep failure modes visible while they are still cheap."
                ),
                implementation_path=(
                    "Name the top product risks before the product document is approved.",
                    "State which non-goals must remain excluded from the first slice.",
                    "Keep risk evidence attached to the approval package so a human can trace it.",
                ),
                critical_analysis=(
                    "If the product document promises too much, hides non-goals, or cannot show "
                    "why the first slice is enough, later layers inherit a fake approval. You "
                    "will get motion, but not a product that anyone can honestly sign off on."
                ),
                convergence_advice=(
                    "Do not approve the product document until the main risks, non-goals, and "
                    f"value boundaries are explicit. {revision_priority_text}"
                ),
                recommendation=(
                    "Keep the first slice small, name the main risks directly, and make the "
                    f"non-goals visible. {revision_priority_text}"
                ),
                evidence=(
                    *(
                        revision_evidence
                        or (
                            "vague first-slice promises usually widen scope and dilute "
                            "approval quality",
                        )
                    ),
                    "strategic_non_goals="
                    + (
                        ", ".join(strategic_intent.non_goals)
                        if strategic_intent is not None
                        else ", ".join(mission_brief.out_of_scope)
                    ),
                ),
                risks=tuple(
                    dict.fromkeys(
                        ("non-goal leakage", "approval ambiguity", *default_risks)
                    )
                ),
            ),
        )

    def decide(
        self,
        mission_brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...] = (),
    ) -> OptionMemo:
        if not cards:
            raise DecisionError("decision requires viewpoint cards")

        roles = {card.role for card in cards}
        required_roles = {
            ViewpointRole.PRODUCT_STRATEGIST,
            ViewpointRole.JTBD_ANALYST,
            ViewpointRole.UX_FLOW_DESIGNER,
            ViewpointRole.BUSINESS_RISK_ANALYST,
        }
        missing = sorted(role.value for role in required_roles - roles)
        if missing:
            raise DecisionError(f"decision requires viewpoint cards from: {', '.join(missing)}")
        if len(roles) != len(cards):
            raise DecisionError("decision requires at most one viewpoint card per role")

        normalized_revisions = self._normalize_revision_comments(revision_comments)
        decision_input = self._compose_decision_input(mission_brief.goal, normalized_revisions)
        modules = self._infer_modules(decision_input)
        recommended_option = self._choose_recommended_option(mission_brief.goal)
        rationale = self._build_rationale(cards, normalized_revisions)
        risks = tuple(
            dict.fromkeys(
                risk
                for card in cards
                for risk in card.risks
            )
        )
        rejected_options = tuple(
            option
            for card in cards
            for option in self._rejected_options_for(card.role)
            if option != recommended_option
        )
        return OptionMemo(
            recommended_option=recommended_option,
            rationale=rationale,
            risks=risks,
            modules=modules,
            rejected_options=tuple(dict.fromkeys(rejected_options)),
        )

    def build_product_document(
        self,
        mission_brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        option_memo: OptionMemo,
        revision_comments: tuple[str, ...] = (),
    ) -> ProductDocument:
        return ProductDocument.from_decision(
            mission_brief,
            cards,
            option_memo,
            revision_comments=self._normalize_revision_comments(revision_comments),
        )

    def build_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: DecisionProgressCallback | None = None,
    ) -> DecisionBundle:
        active_strategy = self._strategy
        if active_strategy is self._rule_strategy:
            if progress_callback is not None:
                progress_callback(
                    {
                        "role_id": "decision_rule_bundle",
                        "role_name": "Decision Rule Bundle",
                        "status": "started",
                    }
                )
            bundle = self._build_rule_bundle(
                raw_request,
                coding_profile=coding_profile,
                revision_comments=revision_comments,
            )
            if progress_callback is not None:
                progress_callback(
                    {
                        "role_id": "decision_rule_bundle",
                        "role_name": "Decision Rule Bundle",
                        "status": "completed",
                    }
                )
            return bundle

        try:
            return active_strategy.build_bundle(
                raw_request,
                coding_profile=coding_profile,
                revision_comments=revision_comments,
                progress_callback=progress_callback,
            )
        except Exception as exc:
            if not self._allow_rule_fallback:
                logger.exception(
                    "LLM decision strategy failed and rule fallback is disabled.",
                    extra={
                        "event": "decision.bundle.failure",
                        "decision_module": "decision",
                        "entity": "bundle",
                        "verb": "fail",
                        "status": "error",
                    },
                )
                raise DecisionError(
                    f"LLM decision strategy failed with rule fallback disabled: {exc}"
                ) from exc
            logger.exception(
                "LLM decision strategy failed; falling back to rule-based decision bundle.",
                extra={
                    "event": "decision.bundle.fallback",
                    "decision_module": "decision",
                    "entity": "bundle",
                    "verb": "fallback",
                    "status": "error",
                },
            )
            fallback_bundle = self._rule_strategy.build_bundle(
                raw_request,
                coding_profile=coding_profile,
                revision_comments=revision_comments,
            )
            return self._with_fallback_notice(fallback_bundle, exc)

    def _build_default_strategy(self) -> DecisionStrategy:
        if not self._should_use_llm_strategy():
            return self._rule_strategy
        return self._build_llm_strategy(self._resolve_model_name())

    def _build_llm_strategy(self, model: str) -> DecisionStrategy:
        return _create_llm_decision_strategy(model)

    def _should_use_llm_strategy(self) -> bool:
        return os.environ.get(ENV_USE_LLM_DECISION, "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

    def _resolve_model_name(self) -> str:
        model = os.environ.get(ENV_CODEX_MODEL, "").strip()
        return model or DEFAULT_CODEX_MODEL

    def _build_rule_bundle(
        self,
        raw_request: str,
        coding_profile: CodingProfile | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> DecisionBundle:
        normalized_revisions = self._normalize_revision_comments(revision_comments)
        strategic_cards = self.collect_strategic_viewpoints(
            raw_request,
            revision_comments=normalized_revisions,
        )
        strategic_intent = self.build_strategic_intent(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=normalized_revisions,
            strategic_cards=strategic_cards,
        )
        brief = self.build_mission_brief(
            raw_request,
            coding_profile=coding_profile,
            revision_comments=normalized_revisions,
            strategic_intent=strategic_intent,
        )
        cards = self.collect_viewpoints(
            brief,
            strategic_intent=strategic_intent,
            revision_comments=normalized_revisions,
        )
        memo = self.decide(brief, cards, revision_comments=normalized_revisions)
        product_document = self.build_product_document(
            brief,
            cards,
            memo,
            revision_comments=normalized_revisions,
        )
        return DecisionBundle(
            strategic_intent=strategic_intent,
            strategic_cards=strategic_cards,
            mission_brief=brief,
            cards=cards,
            option_memo=memo,
            product_document=product_document,
        )

    def _with_fallback_notice(
        self,
        bundle: DecisionBundle,
        error: Exception,
    ) -> DecisionBundle:
        notice = (
            "LLM decision failed and DecisionService fell back to the rule-based "
            f"strategy. Original error: {error}"
        )
        mission_brief = bundle.mission_brief.model_copy(
            update={
                "constraints": tuple(
                    dict.fromkeys((*bundle.mission_brief.constraints, FALLBACK_CONSTRAINT))
                )
            }
        )
        strategic_intent = bundle.strategic_intent.model_copy(
            update={
                "hard_constraints": tuple(
                    dict.fromkeys((*bundle.strategic_intent.hard_constraints, FALLBACK_CONSTRAINT))
                )
            }
        )
        option_memo = bundle.option_memo.model_copy(
            update={
                "rationale": f"{notice} {bundle.option_memo.rationale}",
                "risks": tuple(
                    dict.fromkeys((FALLBACK_CONSTRAINT, *bundle.option_memo.risks))
                ),
            }
        )
        product_document = self.build_product_document(
            mission_brief,
            bundle.cards,
            option_memo,
            revision_comments=bundle.product_document.revision_comments,
        )
        return bundle.model_copy(
            update={
                "strategic_intent": strategic_intent,
                "mission_brief": mission_brief,
                "option_memo": option_memo,
                "product_document": product_document,
            }
        )

    def _infer_modules(self, goal: str) -> tuple[str, ...]:
        lowered = goal.lower()
        modules = ["app"]
        keyword_modules = (
            (("api", "service", "http"), "api"),
            (("workflow", "orchestrat", "mission"), "missions"),
            (("decision", "brief", "memo"), "decision"),
            (("plan", "task", "contract"), "planning"),
            (("executor", "execute", "codex", "workspace", "patch"), "execution"),
            (("qa", "test", "acceptance"), "qa"),
            (("governance", "policy", "rule"), "governance"),
        )
        for keywords, module in keyword_modules:
            if any(keyword in lowered for keyword in keywords):
                modules.append(module)
        return tuple(dict.fromkeys(modules))

    def _build_constraints(
        self,
        profile: CodingProfile,
        lowered_request: str,
        revision_comments: tuple[str, ...],
    ) -> tuple[str, ...]:
        constraints = [
            "package_by_business",
            "human_in_the_loop",
            "tests_required",
            "process_doc_required",
            f"language={profile.language}",
            f"runtime={profile.runtime}",
            f"module_structure={profile.module_structure}",
        ]
        if profile.framework:
            constraints.append(f"framework={profile.framework}")
        if "api" in lowered_request or "service" in lowered_request:
            constraints.append("public_contracts_must_be_explicit")
        if revision_comments:
            constraints.append("human_revision_guidance_applied")
        return tuple(dict.fromkeys(constraints))

    def _build_in_scope(
        self,
        lowered_request: str,
        revision_comments: tuple[str, ...],
        strategic_intent: StrategicIntent | None = None,
    ) -> tuple[str, ...]:
        scope = [
            "approved first slice only",
            "goal-aligned planning and execution evidence",
            "human approval before major stage transitions",
        ]
        if strategic_intent is not None and strategic_intent.target_users:
            scope.append(
                "target users for the first slice: "
                + ", ".join(strategic_intent.target_users)
            )
        if "api" in lowered_request or "service" in lowered_request:
            scope.append("public service boundary for the approved slice")
        if "cli" in lowered_request or "tui" in lowered_request:
            scope.append("operator workflow surface for the approved slice")
        if revision_comments:
            scope.append("latest human revision guidance")
        return tuple(dict.fromkeys(scope))

    def _build_out_of_scope(
        self,
        lowered_request: str,
        revision_comments: tuple[str, ...],
    ) -> tuple[str, ...]:
        non_goals = [
            "unapproved platform rewrite",
            "speculative future integrations without acceptance targets",
            "cross-module abstraction cleanup outside the approved slice",
        ]
        if "oauth" not in lowered_request:
            non_goals.append("oauth and third-party identity expansion")
        if "saas" not in lowered_request and "multi-tenant" not in lowered_request:
            non_goals.append("multi-tenant or SaaS expansion")
        if revision_comments:
            non_goals.append("scope explicitly excluded by human revise guidance")
        return tuple(dict.fromkeys(non_goals))

    def _build_risk_boundaries(
        self,
        lowered_request: str,
        revision_comments: tuple[str, ...],
    ) -> tuple[str, ...]:
        boundaries = [
            "do not widen scope beyond the approved goal brief",
            "do not change public contracts without explicit gate evidence",
            "do not bypass tests, process docs, or acceptance checks",
        ]
        if "api" in lowered_request or "service" in lowered_request:
            boundaries.append("do not grow public API surface outside the approved slice")
        if revision_comments:
            boundaries.append("revise guidance overrides earlier assumptions until re-approved")
        return tuple(dict.fromkeys(boundaries))

    def _build_deliverables(self, lowered_request: str) -> tuple[str, ...]:
        deliverables = [
            "mission brief",
            "viewpoint cards",
            "option memo",
            "task tree",
            "validated execution summary",
        ]
        if "api" in lowered_request or "service" in lowered_request:
            deliverables.append("service contract")
        return tuple(deliverables)

    def _build_acceptance_criteria(self, lowered_request: str) -> tuple[str, ...]:
        criteria = [
            "strategic intent is explicit before product convergence",
            "mission brief is generated from the raw request",
            "all four product convergence viewpoints are available",
            "option memo contains modules, rationale, and risks",
            "task contracts are generated",
            "execution reports are produced",
            "qa evaluation is available",
        ]
        if "api" in lowered_request or "service" in lowered_request:
            criteria.append("public-facing service boundaries are named before execution")
        return tuple(criteria)

    def _infer_goal_risks(self, goal: str) -> tuple[str, ...]:
        lowered = goal.lower()
        risks = ["scope drift"]
        if "api" in lowered or "service" in lowered:
            risks.append("api surface creep")
        if "parallel" in lowered or "concurrent" in lowered:
            risks.append("merge coordination")
        return tuple(dict.fromkeys(risks))

    def _choose_recommended_option(self, goal: str) -> str:
        lowered = goal.lower()
        if "cli" in lowered:
            return "workflow_cli_slice"
        if "api" in lowered or "service" in lowered:
            return "service_first_contract_slice"
        return "contract_first_backend_slice"

    def _infer_target_users(self, lowered_request: str) -> tuple[str, ...]:
        users: list[str] = ["founder or approving operator"]
        if "cli" in lowered_request or "tui" in lowered_request:
            users.append("single local operator")
        if "api" in lowered_request or "service" in lowered_request:
            users.append("integrating developer or system consumer")
        return tuple(dict.fromkeys(users))

    def _infer_user_value(self, raw_request: str) -> str:
        normalized = raw_request.strip()
        return (
            "Turn the vague request into one approval-ready delivery direction that a human "
            f"can actually judge: {normalized}"
        )

    def _build_rationale(
        self,
        cards: tuple[ViewpointCard, ...],
        revision_comments: tuple[str, ...],
    ) -> str:
        recommendations = [card.recommendation for card in cards]
        rationale = " ".join(recommendations)
        if not revision_comments:
            return rationale
        prioritized = self._prioritize_revisions(revision_comments)
        return f"{rationale} Human revise guidance: {' | '.join(prioritized)} (latest first)."

    def _normalize_revision_comments(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(comment.strip() for comment in revision_comments if comment.strip())

    def _compose_decision_input(
        self,
        raw_request: str,
        revision_comments: tuple[str, ...],
    ) -> str:
        if not revision_comments:
            return raw_request
        prioritized = self._prioritize_revisions(revision_comments)
        latest = prioritized[0]
        previous = prioritized[1:]
        if not previous:
            return f"{raw_request}\n\nHighest-priority human revise guidance:\n- {latest}"
        return (
            f"{raw_request}\n\nHighest-priority human revise guidance:\n- {latest}\n\n"
            "Prior accumulated revise guidance:\n- "
            + "\n- ".join(previous)
        )

    def _summarize_revisions(self, revision_comments: tuple[str, ...]) -> str:
        if not revision_comments:
            return ""
        prioritized = self._prioritize_revisions(revision_comments)
        return f" Apply the latest human revise guidance first: {' | '.join(prioritized)}."

    def _revision_priority_text(self, revision_comments: tuple[str, ...]) -> str:
        if not revision_comments:
            return "No human revise guidance is active for this pass."
        prioritized = self._prioritize_revisions(revision_comments)
        latest = prioritized[0]
        if len(prioritized) == 1:
            return f"Latest human revise guidance: {latest}"
        history = " | ".join(prioritized[1:])
        return (
            f"Latest human revise guidance: {latest}. "
            f"Earlier revise guidance that still applies: {history}"
        )

    def _build_viewpoint_card(
        self,
        *,
        role: ViewpointRole,
        summary: str,
        position: str,
        proposal: str,
        implementation_path: tuple[str, ...],
        critical_analysis: str,
        convergence_advice: str,
        recommendation: str,
        evidence: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> ViewpointCard:
        response_markdown = self._render_viewpoint_markdown(
            role=role,
            summary=summary,
            position=position,
            proposal=proposal,
            implementation_path=implementation_path,
            critical_analysis=critical_analysis,
            convergence_advice=convergence_advice,
            recommendation=recommendation,
            evidence=evidence,
            risks=risks,
        )
        return ViewpointCard(
            role=role,
            summary=summary,
            recommendation=recommendation,
            position=position,
            proposal=proposal,
            implementation_path=implementation_path,
            critical_analysis=critical_analysis,
            convergence_advice=convergence_advice,
            response_markdown=response_markdown,
            evidence=evidence,
            risks=risks,
        )

    def _build_strategic_card(
        self,
        *,
        role: StrategicRole,
        summary: str,
        position: str,
        proposal: str,
        implementation_path: tuple[str, ...],
        critical_analysis: str,
        convergence_advice: str,
        recommendation: str,
        evidence: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> StrategicViewpointCard:
        response_markdown = self._render_strategic_markdown(
            role=role,
            summary=summary,
            position=position,
            proposal=proposal,
            implementation_path=implementation_path,
            critical_analysis=critical_analysis,
            convergence_advice=convergence_advice,
            recommendation=recommendation,
            evidence=evidence,
            risks=risks,
        )
        return StrategicViewpointCard(
            role=role,
            summary=summary,
            recommendation=recommendation,
            position=position,
            proposal=proposal,
            implementation_path=implementation_path,
            critical_analysis=critical_analysis,
            convergence_advice=convergence_advice,
            response_markdown=response_markdown,
            evidence=evidence,
            risks=risks,
        )

    def _render_viewpoint_markdown(
        self,
        *,
        role: ViewpointRole,
        summary: str,
        position: str,
        proposal: str,
        implementation_path: tuple[str, ...],
        critical_analysis: str,
        convergence_advice: str,
        recommendation: str,
        evidence: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> str:
        path_lines = "\n".join(f"- {step}" for step in implementation_path)
        evidence_lines = "\n".join(f"- {item}" for item in evidence) if evidence else "- None"
        risk_lines = "\n".join(f"- {item}" for item in risks) if risks else "- None"
        return (
            f"# {role.display_name} View\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Position\n{position}\n\n"
            f"## Proposal\n{proposal}\n\n"
            f"## Implementation Path\n{path_lines}\n\n"
            f"## Critical Analysis\n{critical_analysis}\n\n"
            f"## Convergence Advice\n{convergence_advice}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"## Evidence\n{evidence_lines}\n\n"
            f"## Risks\n{risk_lines}\n"
        )

    def _render_strategic_markdown(
        self,
        *,
        role: StrategicRole,
        summary: str,
        position: str,
        proposal: str,
        implementation_path: tuple[str, ...],
        critical_analysis: str,
        convergence_advice: str,
        recommendation: str,
        evidence: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> str:
        path_lines = "\n".join(f"- {step}" for step in implementation_path)
        evidence_lines = "\n".join(f"- {item}" for item in evidence) if evidence else "- None"
        risk_lines = "\n".join(f"- {item}" for item in risks) if risks else "- None"
        return (
            f"# {role.display_name}\n\n"
            f"## Summary\n{summary}\n\n"
            f"## Position\n{position}\n\n"
            f"## Proposal\n{proposal}\n\n"
            f"## Implementation Path\n{path_lines}\n\n"
            f"## Critical Analysis\n{critical_analysis}\n\n"
            f"## Convergence Advice\n{convergence_advice}\n\n"
            f"## Recommendation\n{recommendation}\n\n"
            f"## Evidence\n{evidence_lines}\n\n"
            f"## Risks\n{risk_lines}\n"
        )

    def _prioritize_revisions(self, revision_comments: tuple[str, ...]) -> tuple[str, ...]:
        if not revision_comments:
            return ()
        latest = revision_comments[-1]
        previous = revision_comments[:-1]
        return (latest, *previous)

    def _rejected_options_for(self, role: ViewpointRole) -> tuple[str, ...]:
        if role is ViewpointRole.PRODUCT_STRATEGIST:
            return ("unbounded_feature_sprawl",)
        if role is ViewpointRole.JTBD_ANALYST:
            return ("feature_list_without_user_job",)
        if role is ViewpointRole.UX_FLOW_DESIGNER:
            return ("fragmented_flow_without_end_to_end_path",)
        return ("scope_promise_without_risk_guardrails",)

    def _resolve_prompt_contract_role(
        self,
        role: PromptContractRole | str,
    ) -> PromptContractRole:
        if isinstance(role, PromptContractRole):
            return role
        normalized_role = role.strip()
        if not normalized_role:
            raise DecisionError("prompt contract role must not be empty")
        resolved_role = coerce_prompt_contract_role(normalized_role)
        if isinstance(resolved_role, PromptContractRole):
            return resolved_role
        raise DecisionError(f"unsupported prompt contract role: {role}")

    def _resolve_strategic_prompt_contract_role(
        self,
        role: StrategicPromptContractRole | str,
    ) -> StrategicPromptContractRole:
        if isinstance(role, StrategicPromptContractRole):
            return role
        normalized_role = role.strip().lower().replace("-", "_").replace(" ", "_")
        if not normalized_role:
            raise DecisionError("strategic prompt contract role must not be empty")
        try:
            return StrategicPromptContractRole(normalized_role)
        except ValueError as exc:
            raise DecisionError(f"unsupported strategic prompt contract role: {role}") from exc
