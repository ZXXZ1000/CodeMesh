from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from codemesh.artifacts import CodingProfile
from codemesh.shared import StrictModel

NormalizedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _normalize_role_token(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


class ViewpointRole(StrEnum):
    PRODUCT_STRATEGIST = "product_strategist"
    JTBD_ANALYST = "jtbd_analyst"
    UX_FLOW_DESIGNER = "ux_flow_designer"
    BUSINESS_RISK_ANALYST = "business_risk_analyst"

    @property
    def display_name(self) -> str:
        return {
            ViewpointRole.PRODUCT_STRATEGIST: "Product Strategist",
            ViewpointRole.JTBD_ANALYST: "JTBD Analyst",
            ViewpointRole.UX_FLOW_DESIGNER: "UX-Flow Designer",
            ViewpointRole.BUSINESS_RISK_ANALYST: "Business-Risk Analyst",
        }[self]


class StrategicRole(StrEnum):
    STRATEGIC_OWNER = "strategic_owner"
    USER_VALUE_INTERPRETER = "user_value_interpreter"
    CONSTRAINT_ANALYST = "constraint_analyst"
    STRATEGY_SYNTHESIZER = "strategy_synthesizer"

    @property
    def display_name(self) -> str:
        return {
            StrategicRole.STRATEGIC_OWNER: "Strategic Owner",
            StrategicRole.USER_VALUE_INTERPRETER: "User-Value Interpreter",
            StrategicRole.CONSTRAINT_ANALYST: "Constraint Analyst",
            StrategicRole.STRATEGY_SYNTHESIZER: "Strategy Synthesizer",
        }[self]


class PromptContractRole(StrEnum):
    PRODUCT_STRATEGIST = "product_strategist"
    JTBD_ANALYST = "jtbd_analyst"
    UX_FLOW_DESIGNER = "ux_flow_designer"
    BUSINESS_RISK_ANALYST = "business_risk_analyst"
    PRODUCT_INTEGRATOR = "product_integrator"

    @property
    def display_name(self) -> str:
        return {
            PromptContractRole.PRODUCT_STRATEGIST: "Product Strategist",
            PromptContractRole.JTBD_ANALYST: "JTBD Analyst",
            PromptContractRole.UX_FLOW_DESIGNER: "UX-Flow Designer",
            PromptContractRole.BUSINESS_RISK_ANALYST: "Business-Risk Analyst",
            PromptContractRole.PRODUCT_INTEGRATOR: "Product Integrator",
        }[self]


class StrategicPromptContractRole(StrEnum):
    STRATEGIC_OWNER = "strategic_owner"
    USER_VALUE_INTERPRETER = "user_value_interpreter"
    CONSTRAINT_ANALYST = "constraint_analyst"
    STRATEGY_SYNTHESIZER = "strategy_synthesizer"

    @property
    def display_name(self) -> str:
        return {
            StrategicPromptContractRole.STRATEGIC_OWNER: "Strategic Owner",
            StrategicPromptContractRole.USER_VALUE_INTERPRETER: "User-Value Interpreter",
            StrategicPromptContractRole.CONSTRAINT_ANALYST: "Constraint Analyst",
            StrategicPromptContractRole.STRATEGY_SYNTHESIZER: "Strategy Synthesizer",
        }[self]


LEGACY_VIEWPOINT_ROLE_ALIASES: dict[str, ViewpointRole] = {
    "strategist": ViewpointRole.PRODUCT_STRATEGIST,
    "product_strategist": ViewpointRole.PRODUCT_STRATEGIST,
    "scout": ViewpointRole.JTBD_ANALYST,
    "jtbd_analyst": ViewpointRole.JTBD_ANALYST,
    "explorer": ViewpointRole.UX_FLOW_DESIGNER,
    "ux_flow_designer": ViewpointRole.UX_FLOW_DESIGNER,
    "critic": ViewpointRole.BUSINESS_RISK_ANALYST,
    "business_risk_analyst": ViewpointRole.BUSINESS_RISK_ANALYST,
}

LEGACY_STRATEGIC_ROLE_ALIASES: dict[str, StrategicRole] = {
    "strategic_owner": StrategicRole.STRATEGIC_OWNER,
    "user_value_interpreter": StrategicRole.USER_VALUE_INTERPRETER,
    "constraint_analyst": StrategicRole.CONSTRAINT_ANALYST,
    "strategy_synthesizer": StrategicRole.STRATEGY_SYNTHESIZER,
}

LEGACY_PROMPT_ROLE_ALIASES: dict[str, PromptContractRole] = {
    "strategist": PromptContractRole.PRODUCT_STRATEGIST,
    "product_strategist": PromptContractRole.PRODUCT_STRATEGIST,
    "scout": PromptContractRole.JTBD_ANALYST,
    "jtbd_analyst": PromptContractRole.JTBD_ANALYST,
    "explorer": PromptContractRole.UX_FLOW_DESIGNER,
    "ux_flow_designer": PromptContractRole.UX_FLOW_DESIGNER,
    "critic": PromptContractRole.BUSINESS_RISK_ANALYST,
    "business_risk_analyst": PromptContractRole.BUSINESS_RISK_ANALYST,
    "decider": PromptContractRole.PRODUCT_INTEGRATOR,
    "product_integrator": PromptContractRole.PRODUCT_INTEGRATOR,
}

LEGACY_STRATEGIC_PROMPT_ROLE_ALIASES: dict[str, StrategicPromptContractRole] = {
    "strategic_owner": StrategicPromptContractRole.STRATEGIC_OWNER,
    "user_value_interpreter": StrategicPromptContractRole.USER_VALUE_INTERPRETER,
    "constraint_analyst": StrategicPromptContractRole.CONSTRAINT_ANALYST,
    "strategy_synthesizer": StrategicPromptContractRole.STRATEGY_SYNTHESIZER,
}


def coerce_viewpoint_role(value: object) -> object:
    if isinstance(value, ViewpointRole):
        return value
    if isinstance(value, str):
        normalized = _normalize_role_token(value)
        if normalized in LEGACY_VIEWPOINT_ROLE_ALIASES:
            return LEGACY_VIEWPOINT_ROLE_ALIASES[normalized]
    return value


def coerce_strategic_role(value: object) -> object:
    if isinstance(value, StrategicRole):
        return value
    if isinstance(value, str):
        normalized = _normalize_role_token(value)
        if normalized in LEGACY_STRATEGIC_ROLE_ALIASES:
            return LEGACY_STRATEGIC_ROLE_ALIASES[normalized]
    return value


def coerce_prompt_contract_role(value: object) -> object:
    if isinstance(value, PromptContractRole):
        return value
    if isinstance(value, str):
        normalized = _normalize_role_token(value)
        if normalized in LEGACY_PROMPT_ROLE_ALIASES:
            return LEGACY_PROMPT_ROLE_ALIASES[normalized]
    return value


def coerce_strategic_prompt_contract_role(value: object) -> object:
    if isinstance(value, StrategicPromptContractRole):
        return value
    if isinstance(value, str):
        normalized = _normalize_role_token(value)
        if normalized in LEGACY_STRATEGIC_PROMPT_ROLE_ALIASES:
            return LEGACY_STRATEGIC_PROMPT_ROLE_ALIASES[normalized]
    return value


class StrategicIntent(StrictModel):
    artifact_type: Literal["strategic_intent"] = "strategic_intent"
    version: int = 1
    goal: NormalizedText
    mission_intent: NormalizedText
    target_users: tuple[str, ...] = ()
    user_value: NormalizedText
    success_criteria: tuple[str, ...] = ()
    risk_budget: tuple[str, ...] = ()
    non_goals: tuple[str, ...] = ()
    hard_constraints: tuple[str, ...] = ()
    revision_comments: tuple[str, ...] = ()

    @field_validator(
        "target_users",
        "success_criteria",
        "risk_budget",
        "non_goals",
        "hard_constraints",
        "revision_comments",
    )
    @classmethod
    def _normalize_strategy_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class MissionBrief(StrictModel):
    artifact_type: Literal["mission_brief"] = "mission_brief"
    version: int = 1
    goal: NormalizedText
    in_scope: tuple[str, ...] = ()
    out_of_scope: tuple[str, ...] = ()
    risk_boundaries: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    deliverables: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    coding_profile: CodingProfile

    @field_validator(
        "in_scope",
        "out_of_scope",
        "risk_boundaries",
        "constraints",
        "deliverables",
        "acceptance_criteria",
    )
    @classmethod
    def _normalize_text_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    def as_goal_brief(self) -> GoalBrief:
        return GoalBrief(
            goal=self.goal,
            in_scope=self.in_scope,
            out_of_scope=self.out_of_scope,
            acceptance_criteria=self.acceptance_criteria,
            risk_boundaries=self.risk_boundaries,
            coding_profile=self.coding_profile,
        )


class GoalBrief(StrictModel):
    artifact_type: Literal["goal_brief"] = "goal_brief"
    version: int = 1
    goal: NormalizedText
    in_scope: tuple[str, ...] = ()
    out_of_scope: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    risk_boundaries: tuple[str, ...] = ()
    approved_product_modules: tuple[str, ...] = ()
    execution_modules: tuple[str, ...] = ()
    module_traceability: tuple[str, ...] = ()
    product_execution_mapping_ref: str | None = None
    coding_profile: CodingProfile

    @field_validator(
        "in_scope",
        "out_of_scope",
        "acceptance_criteria",
        "risk_boundaries",
        "approved_product_modules",
        "execution_modules",
        "module_traceability",
    )
    @classmethod
    def _normalize_goal_text_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class ProductViewpoint(StrictModel):
    role: ViewpointRole
    stance: NormalizedText
    recommendation: NormalizedText
    evidence: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()

    @field_validator("evidence", "risks")
    @classmethod
    def _normalize_supporting_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, value: object) -> object:
        return coerce_viewpoint_role(value)


class StrategicViewpointCard(StrictModel):
    role: StrategicRole
    summary: NormalizedText
    recommendation: NormalizedText
    position: str | None = None
    proposal: str | None = None
    implementation_path: tuple[str, ...] = ()
    critical_analysis: str | None = None
    convergence_advice: str | None = None
    response_markdown: str | None = None
    evidence: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()

    @field_validator("implementation_path", "evidence", "risks")
    @classmethod
    def _normalize_supporting_details(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, value: object) -> object:
        return coerce_strategic_role(value)


class ViewpointCard(StrictModel):
    role: ViewpointRole
    summary: NormalizedText
    recommendation: NormalizedText
    position: str | None = None
    proposal: str | None = None
    implementation_path: tuple[str, ...] = ()
    critical_analysis: str | None = None
    convergence_advice: str | None = None
    response_markdown: str | None = None
    evidence: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()

    @field_validator("implementation_path", "evidence", "risks")
    @classmethod
    def _normalize_supporting_details(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, value: object) -> object:
        return coerce_viewpoint_role(value)


class PromptOutputField(StrictModel):
    field: NormalizedText
    description: NormalizedText


class PromptContract(StrictModel):
    role: PromptContractRole
    objective: NormalizedText
    allowed_inputs: tuple[str, ...] = Field(min_length=1)
    forbidden_behaviors: tuple[str, ...] = Field(min_length=1)
    required_output_schema: tuple[PromptOutputField, ...] = Field(min_length=1)
    system_prompt_template: NormalizedText
    negative_example: tuple[str, ...] = Field(min_length=1)

    @field_validator("allowed_inputs", "forbidden_behaviors", "negative_example")
    @classmethod
    def _normalize_contract_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, value: object) -> object:
        return coerce_prompt_contract_role(value)


class StrategicPromptContract(StrictModel):
    role: StrategicPromptContractRole
    objective: NormalizedText
    allowed_inputs: tuple[str, ...] = Field(min_length=1)
    forbidden_behaviors: tuple[str, ...] = Field(min_length=1)
    required_output_schema: tuple[PromptOutputField, ...] = Field(min_length=1)
    system_prompt_template: NormalizedText
    negative_example: tuple[str, ...] = Field(min_length=1)

    @field_validator("allowed_inputs", "forbidden_behaviors", "negative_example")
    @classmethod
    def _normalize_contract_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, value: object) -> object:
        return coerce_strategic_prompt_contract_role(value)


class OptionMemo(StrictModel):
    artifact_type: Literal["option_memo"] = "option_memo"
    version: int = 1
    recommended_option: NormalizedText
    rationale: NormalizedText
    risks: tuple[str, ...] = ()
    modules: tuple[str, ...] = ()
    rejected_options: tuple[str, ...] = ()

    @field_validator("risks", "modules", "rejected_options")
    @classmethod
    def _normalize_option_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class UserStory(StrictModel):
    title: NormalizedText
    description: NormalizedText
    acceptance_criteria: tuple[str, ...] = Field(min_length=1)

    @field_validator("acceptance_criteria")
    @classmethod
    def _normalize_story_acceptance(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


def _infer_primary_story_actor(goal: str) -> str:
    lowered = goal.lower()
    if any(token in lowered for token in ("api", "service", "sdk", "http")):
        return "integrating developer"
    if any(token in lowered for token in ("cli", "shell", "tui", "operator")):
        return "operator"
    if any(token in lowered for token in ("approval", "review", "gate")):
        return "human approver"
    return "operator"


class ProductDocument(StrictModel):
    artifact_type: Literal["product_document"] = "product_document"
    version: int = 1
    title: NormalizedText
    goal: NormalizedText
    problem_statement: NormalizedText
    target_outcome: NormalizedText
    user_value: NormalizedText
    product_narrative: NormalizedText = "Product narrative pending explicit convergence."
    user_stories: tuple[UserStory, ...] = ()
    in_scope: tuple[str, ...] = ()
    out_of_scope: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    deliverables: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    key_risks: tuple[str, ...] = ()
    recommended_option: NormalizedText
    recommended_modules: tuple[str, ...] = ()
    decision_rationale: NormalizedText
    revision_comments: tuple[str, ...] = ()
    viewpoints: tuple[ProductViewpoint, ...] = ()

    @field_validator(
        "in_scope",
        "out_of_scope",
        "constraints",
        "deliverables",
        "acceptance_criteria",
        "key_risks",
        "recommended_modules",
        "revision_comments",
    )
    @classmethod
    def _normalize_document_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())

    @classmethod
    def from_decision(
        cls,
        brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        option_memo: OptionMemo,
        *,
        revision_comments: tuple[str, ...] = (),
    ) -> ProductDocument:
        product_strategist_card = next(
            (card for card in cards if card.role is ViewpointRole.PRODUCT_STRATEGIST),
            None,
        )
        jtbd_card = next(
            (card for card in cards if card.role is ViewpointRole.JTBD_ANALYST),
            None,
        )
        risk_card = next(
            (card for card in cards if card.role is ViewpointRole.BUSINESS_RISK_ANALYST),
            None,
        )
        ux_card = next(
            (card for card in cards if card.role is ViewpointRole.UX_FLOW_DESIGNER),
            None,
        )
        problem_statement = (
            jtbd_card.summary
            if jtbd_card is not None
            else product_strategist_card.summary
            if product_strategist_card is not None
            else f"Converge the first approved slice for: {brief.goal}"
        )
        target_outcome = (
            product_strategist_card.proposal
            if product_strategist_card is not None and product_strategist_card.proposal
            else option_memo.rationale
        )
        user_value = (
            jtbd_card.recommendation
            if jtbd_card is not None
            else product_strategist_card.recommendation
            if product_strategist_card is not None
            else "Produce an approved, bounded first slice before execution starts."
        )
        viewpoints = tuple(
            ProductViewpoint(
                role=card.role,
                stance=card.position or card.summary,
                recommendation=card.recommendation,
                evidence=card.evidence,
                risks=card.risks,
            )
            for card in cards
        )
        key_risks = option_memo.risks or tuple(
            dict.fromkeys(
                risk
                for card in ((risk_card,) if risk_card is not None else cards)
                for risk in card.risks
            )
        )
        primary_actor = _infer_primary_story_actor(brief.goal)
        product_narrative = (
            "The approved slice begins with a real operator need: "
            f"{problem_statement} "
            "The product must carry one bounded path from that trigger to a visible result: "
            f"{target_outcome} "
            "Human approval remains anchored to the promised user value, the explicit "
            f"non-goals, and the acceptance checks that keep the slice honest: {user_value}"
        )
        user_stories = (
            UserStory(
                title="Primary Value Story",
                description=(
                    f"As an {primary_actor}, I want one bounded path for {brief.goal} "
                    f"so that I can reach the approved outcome without waiting for a "
                    "future rewrite."
                ),
                acceptance_criteria=tuple(
                    dict.fromkeys(
                        (
                            *brief.acceptance_criteria[:2],
                            f"{primary_actor} can identify the approved slice without "
                            "reading architecture jargon",
                            f"the delivered slice preserves the promised outcome: {target_outcome}",
                        )
                    )
                ),
            ),
            UserStory(
                title="Operator Flow Story",
                description=(
                    "As the operator, I want one complete interaction path through the "
                    "approved slice so that I can enter, act, observe progress, and finish "
                    "without guessing the next step."
                ),
                acceptance_criteria=tuple(
                    dict.fromkeys(
                        (
                            *tuple(
                                f"the approved flow keeps this step explicit: {step}"
                                for step in (ux_card.implementation_path[:2] if ux_card else ())
                            ),
                            (
                                "the first approved path includes a visible result "
                                "and a recovery path"
                            ),
                            (
                                "the interaction stays inside the approved scope "
                                "without future-only branches"
                            ),
                        )
                    )
                ),
            ),
            UserStory(
                title="Approval Story",
                description=(
                    "As the human approver, I want the product package to show one clear "
                    "value promise, explicit risks, and visible non-goals so that I can "
                    "approve or send back the slice without ambiguity."
                ),
                acceptance_criteria=tuple(
                    dict.fromkeys(
                        (
                            *tuple(
                                f"the approval package keeps this risk visible: {risk}"
                                for risk in key_risks[:2]
                            ),
                            *tuple(
                                f"the approval package keeps this non-goal explicit: {item}"
                                for item in brief.out_of_scope[:2]
                            ),
                            (
                                "the approval package names the first approved slice "
                                "and the reason it is enough for now"
                            ),
                        )
                    )
                ),
            ),
        )
        return cls(
            title=brief.goal,
            goal=brief.goal,
            problem_statement=problem_statement,
            target_outcome=target_outcome,
            user_value=user_value,
            product_narrative=product_narrative,
            user_stories=user_stories,
            in_scope=brief.in_scope,
            out_of_scope=brief.out_of_scope,
            constraints=brief.constraints,
            deliverables=brief.deliverables,
            acceptance_criteria=brief.acceptance_criteria,
            key_risks=key_risks,
            recommended_option=option_memo.recommended_option,
            recommended_modules=option_memo.modules,
            decision_rationale=option_memo.rationale,
            revision_comments=revision_comments,
            viewpoints=viewpoints,
        )


class DecisionBundle(StrictModel):
    strategic_intent: StrategicIntent
    strategic_cards: tuple[StrategicViewpointCard, ...] = Field(min_length=1)
    mission_brief: MissionBrief
    cards: tuple[ViewpointCard, ...] = Field(min_length=1)
    option_memo: OptionMemo
    product_document: ProductDocument
