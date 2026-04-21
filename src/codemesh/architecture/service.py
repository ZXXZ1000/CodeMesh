from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

from codemesh.architecture.models import (
    ArchitectureApprovalVerdict,
    ArchitectureBundle,
    ArchitecturePromptContract,
    ArchitectureRole,
    ArchitectureViewpointCard,
    OssLeverageMemo,
)
from codemesh.decision import MissionBrief, OptionMemo, ProductDocument
from codemesh.planning import ArchitectureDocument, PlanningService, PlanTemplate


class ArchitectureError(RuntimeError):
    pass


FALLBACK_CONSTRAINT = "llm_architecture_fallback"
logger = logging.getLogger(__name__)

ArchitectureProgressCallback = Callable[[dict[str, str]], None]


class ArchitectureStrategy(Protocol):
    def build_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: ArchitectureProgressCallback | None = None,
    ) -> ArchitectureBundle:
        ...


def _prompt(
    *,
    role: ArchitectureRole,
    objective: str,
    allowed_inputs: tuple[str, ...],
    forbidden_behaviors: tuple[str, ...],
    required_output_schema: tuple[str, ...],
) -> ArchitecturePromptContract:
    allowed = ", ".join(allowed_inputs)
    forbidden = "; ".join(forbidden_behaviors)
    required = ", ".join(required_output_schema)
    return ArchitecturePromptContract(
        role=role,
        objective=objective,
        allowed_inputs=allowed_inputs,
        forbidden_behaviors=forbidden_behaviors,
        required_output_schema=required_output_schema,
        system_prompt_template=(
            f"You are the {role.value}. Your only job is to {objective}. "
            f"Consume only: {allowed}. Return only the following structured fields: {required}. "
            f"Never do the following: {forbidden}. Do not redefine product scope. "
            "Use approval language, not compiler jargon. Deduplicate repeated risks and "
            "state architecture invariants explicitly when they matter. "
            "Escalate instead of crossing the architecture boundary. "
            "Every scalar field must be one plain natural-language string. Only explicitly "
            "listed array fields may be arrays. `response_markdown` must be one markdown string "
            "with real newlines, not an array of lines or escaped newline text. "
            "IMPORTANT: Always respond in the same language as the approved product document."
        ),
        negative_example=(
            "Bad: 'Change the product goal first, then decide the architecture while coding.'",
        ),
    )


PROMPT_CONTRACTS: tuple[ArchitecturePromptContract, ...] = (
    _prompt(
        role=ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST,
        objective=(
            "judge whether the approved product slice should reuse, vendor, fork, or rebuild "
            "open-source components before architecture freezes"
        ),
        allowed_inputs=(
            "approved product_document",
            "mission_brief constraints",
            "option_memo modules",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not invent repositories, licenses, or benchmarks that were not provided.",
            "Do not finalize architecture boundaries or task decomposition.",
            "Do not write code or implementation patches.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "decision_class",
            "why_not_others",
            "blocking_unknowns",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.SYSTEM_ARCHITECT,
        objective=(
            "convert the approved product document into one coherent system shape "
            "with explicit module responsibilities"
        ),
        allowed_inputs=(
            "approved product_document",
            "mission_brief constraints",
            "option_memo modules",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not redefine product scope.",
            "Do not skip module responsibilities.",
            "Do not invent new business goals.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "proposed_module_vocabulary",
            "module_graph_summary",
            "blocking_mismatches",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.DOMAIN_BOUNDARY_ARCHITECT,
        objective="freeze module boundaries so task contracts can stay isolated later",
        allowed_inputs=(
            "approved product_document",
            "recommended modules",
            "mission_brief constraints",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not merge unrelated modules for convenience.",
            "Do not leave ownership boundaries vague.",
            "Do not move work into shared unless strictly justified.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "boundary_table",
            "owned_paths_expectation",
            "forbidden_crossings",
            "needs_send_back",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.DATA_API_ARCHITECT,
        objective="define data flow and interface contracts between approved modules",
        allowed_inputs=(
            "approved product_document",
            "module responsibilities",
            "acceptance criteria",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not leave interfaces implicit.",
            "Do not push cross-module coordination into chat context.",
            "Do not invent external dependencies without evidence.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "interface_contracts_required",
            "semantic_fields_required",
            "fallback_source_rules",
            "error_semantics",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.RELIABILITY_SECURITY_ARCHITECT,
        objective="capture quality attributes, failure boundaries, and operational constraints",
        allowed_inputs=(
            "approved product_document",
            "mission_brief risk boundaries",
            "implementation constraints",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not defer reliability rules to execution.",
            "Do not ignore explicit risk boundaries.",
            "Do not widen scope with speculative hardening.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "quality_gates",
            "failure_modes",
            "observability_requirements",
            "do_not_regress_rules",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.DELIVERY_ARCHITECT,
        objective="make the architecture decomposable into isolated branch and leaf tasks",
        allowed_inputs=(
            "approved architecture outline",
            "recommended modules",
            "acceptance criteria",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not let atomic executors define their own scope.",
            "Do not omit decomposition rules.",
            "Do not couple delivery slices through hidden shared state.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "required_branches",
            "leaf_pattern",
            "scope_contract_requirements",
            "rollback_requirements",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
    _prompt(
        role=ArchitectureRole.ARCHITECTURE_INTEGRATOR,
        objective=(
            "merge all architecture viewpoints into one reviewable architecture document "
            "with an explicit approval verdict"
        ),
        allowed_inputs=(
            "all architecture viewpoint outputs",
            "approved product_document",
            "human revise comments",
        ),
        forbidden_behaviors=(
            "Do not bypass conflicting concerns.",
            "Do not return only slogans.",
            "Do not start planning or execution.",
            "Do not imply approval when blocking items still require revision.",
        ),
        required_output_schema=(
            "summary",
            "recommendation",
            "approval_verdict",
            "blocking_items",
            "must_fix_before_freeze",
            "evidence",
            "risks",
            "response_markdown",
        ),
    ),
)


class _RuleArchitectureStrategy:
    def __init__(self, service: ArchitectureService) -> None:
        self._service = service

    def build_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: ArchitectureProgressCallback | None = None,
    ) -> ArchitectureBundle:
        if progress_callback is not None:
            progress_callback(
                {
                    "role_id": "architecture_rule_bundle",
                    "role_name": "Architecture Rule Bundle",
                    "status": "started",
                }
            )
        return self._service._build_rule_bundle(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            modules=modules,
            product_document_ref=product_document_ref,
            plan_template=plan_template,
            revision_comments=revision_comments,
        )


class ArchitectureService:
    def __init__(
        self,
        planning_service: PlanningService | None = None,
        strategy: ArchitectureStrategy | None = None,
        *,
        allow_rule_fallback: bool = True,
    ) -> None:
        self._planning_service = planning_service or PlanningService()
        self._contracts = PROMPT_CONTRACTS
        self._contract_index = {contract.role: contract for contract in self._contracts}
        self._rule_strategy: ArchitectureStrategy = _RuleArchitectureStrategy(self)
        self._allow_rule_fallback = allow_rule_fallback
        self._strategy = strategy or self._rule_strategy

    def get_prompt_contracts(self) -> tuple[ArchitecturePromptContract, ...]:
        return tuple(contract.model_copy(deep=True) for contract in self._contracts)

    def get_system_prompt(self, role: ArchitectureRole | str) -> str:
        resolved_role = ArchitectureRole(role)
        return self._contract_index[resolved_role].system_prompt_template

    def build_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
        revision_comments: tuple[str, ...] = (),
        progress_callback: ArchitectureProgressCallback | None = None,
    ) -> ArchitectureBundle:
        active_strategy = self._strategy
        if active_strategy is self._rule_strategy:
            if progress_callback is not None:
                progress_callback(
                    {
                        "role_id": "architecture_rule_bundle",
                        "role_name": "Architecture Rule Bundle",
                        "status": "started",
                    }
                )
            bundle = self._with_document_synthesis(
                self._build_rule_bundle(
                    product_document=product_document,
                    mission_brief=mission_brief,
                    option_memo=option_memo,
                    modules=modules,
                    product_document_ref=product_document_ref,
                    plan_template=plan_template,
                    revision_comments=revision_comments,
                )
            )
            if progress_callback is not None:
                progress_callback(
                    {
                        "role_id": "architecture_rule_bundle",
                        "role_name": "Architecture Rule Bundle",
                        "status": "completed",
                    }
                )
            return bundle

        try:
            bundle = active_strategy.build_bundle(
                product_document=product_document,
                mission_brief=mission_brief,
                option_memo=option_memo,
                modules=modules,
                product_document_ref=product_document_ref,
                plan_template=plan_template,
                revision_comments=revision_comments,
                progress_callback=progress_callback,
            )
            return self._with_document_synthesis(bundle)
        except Exception as exc:
            if not self._allow_rule_fallback:
                logger.exception(
                    "LLM architecture strategy failed and rule fallback is disabled.",
                    extra={
                        "event": "architecture.bundle.failure",
                        "architecture_module": "architecture",
                        "entity": "bundle",
                        "verb": "fail",
                        "status": "error",
                    },
                )
                raise ArchitectureError(
                    f"LLM architecture strategy failed with rule fallback disabled: {exc}"
                ) from exc
            logger.exception(
                "LLM architecture strategy failed; falling back to rule-based architecture bundle.",
                extra={
                    "event": "architecture.bundle.fallback",
                    "architecture_module": "architecture",
                    "entity": "bundle",
                    "verb": "fallback",
                    "status": "error",
                },
            )
            fallback_bundle = self._rule_strategy.build_bundle(
                product_document=product_document,
                mission_brief=mission_brief,
                option_memo=option_memo,
                modules=modules,
                product_document_ref=product_document_ref,
                plan_template=plan_template,
                revision_comments=revision_comments,
            )
            return self._with_fallback_notice(
                self._with_document_synthesis(fallback_bundle),
                exc,
            )

    def _build_rule_bundle(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
        revision_comments: tuple[str, ...] = (),
    ) -> ArchitectureBundle:
        architecture_document = self._planning_service.build_architecture_document(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            modules=modules,
            product_document_ref=product_document_ref,
            plan_template=plan_template,
        )
        oss_leverage_memo = self._build_oss_leverage_memo(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            revision_comments=revision_comments,
        )
        cards = self._build_cards(
            product_document=product_document,
            mission_brief=mission_brief,
            option_memo=option_memo,
            architecture_document=architecture_document,
            oss_leverage_memo=oss_leverage_memo,
            revision_comments=revision_comments,
        )
        return ArchitectureBundle(
            oss_leverage_memo=oss_leverage_memo,
            architecture_document=architecture_document,
            cards=cards,
        )

    def _build_cards(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        architecture_document: ArchitectureDocument,
        oss_leverage_memo: OssLeverageMemo,
        revision_comments: tuple[str, ...],
    ) -> tuple[ArchitectureViewpointCard, ...]:
        approved_product_modules = (
            ", ".join(
                architecture_document.approved_product_modules
                or product_document.recommended_modules
                or option_memo.modules
            )
            or "none"
        )
        execution_modules = ", ".join(architecture_document.recommended_modules) or "none"
        module_count = len(architecture_document.module_responsibilities)
        flow_count = len(architecture_document.data_flow)
        interface_count = len(architecture_document.interface_contracts)
        boundary_count = len(architecture_document.boundary_rules)
        termination_contract = architecture_document.termination_contract
        revision_line = (
            " | Human revise comments: " + " | ".join(revision_comments)
            if revision_comments
            else ""
        )
        return (
            ArchitectureViewpointCard(
                role=ArchitectureRole.OPEN_SOURCE_LEVERAGE_ANALYST,
                summary=(
                    f"OSS leverage decision: {oss_leverage_memo.decision} for modules "
                    f"{approved_product_modules}."
                ),
                recommendation=oss_leverage_memo.rationale,
                evidence=(
                    *oss_leverage_memo.candidate_components,
                    *oss_leverage_memo.extensibility_notes,
                )
                or ("no specific OSS candidates were recorded",),
                risks=tuple(
                    dict.fromkeys(
                        (
                            *oss_leverage_memo.license_risks,
                            *oss_leverage_memo.maturity_risks,
                        )
                    )
                )
                or ("no explicit OSS leverage risks were recorded",),
                response_markdown=(
                    f"OSS leverage decision: {oss_leverage_memo.decision}. "
                    f"{oss_leverage_memo.rationale}{revision_line}"
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.SYSTEM_ARCHITECT,
                summary=(
                    f"Freeze one coherent system shape for {product_document.goal} "
                    f"across {module_count} execution modules."
                ),
                recommendation=(
                    "Keep the architecture anchored to explicit module ownership, a single "
                    "approved product goal, and an explicit separation between approved "
                    "product modules and execution modules."
                ),
                evidence=(
                    f"approved product modules: {approved_product_modules}",
                    f"execution modules: {execution_modules}",
                    f"target outcome: {product_document.target_outcome}",
                ),
                risks=(
                    "architecture may drift if execution expands beyond approved product modules",
                ),
                response_markdown=(
                    "System shape must stay inside the approved goal while keeping "
                    f"product modules ({approved_product_modules}) and execution modules "
                    f"({execution_modules}) explicit.{revision_line}"
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.DOMAIN_BOUNDARY_ARCHITECT,
                summary=(
                    "Each approved module must own a narrow slice with explicit paths "
                    "before planning starts."
                ),
                recommendation=(
                    "Preserve module independence so later task contracts can declare "
                    "owned/readable/forbidden paths cleanly."
                ),
                evidence=tuple(
                    f"{module.module} owns {len(module.owned_paths)} path roots"
                    for module in architecture_document.module_responsibilities
                )
                + architecture_document.architecture_invariants,
                risks=(
                    "shared abstractions introduced too early will destroy isolation",
                    (
                        "execution modules without explicit product-scope traceability "
                        "must stay blocked"
                    ),
                ),
                response_markdown=(
                    "Ownership boundaries are explicit for execution modules "
                    f"{execution_modules}, and they must remain traceable to approved product "
                    f"modules {approved_product_modules}.{revision_line}"
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.DATA_API_ARCHITECT,
                summary=(
                    f"Expose {interface_count} explicit interface contracts and "
                    f"{flow_count} ordered flow steps."
                    + (
                        " Canonical termination kinds: "
                        + ", ".join(
                            kind.value for kind in termination_contract.terminal_kinds
                        )
                        + "."
                        if termination_contract is not None
                        else ""
                    )
                ),
                recommendation=(
                    "Treat interfaces and data flow as the only legal coordination surface "
                    "between modules."
                ),
                evidence=tuple(
                    f"{contract.name}: {contract.producer} -> {contract.consumer}"
                    for contract in architecture_document.interface_contracts
                )
                + (f"execution modules: {execution_modules}",),
                risks=(
                    "implicit hand-offs would reintroduce agent-to-agent context leakage",
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.RELIABILITY_SECURITY_ARCHITECT,
                summary=(
                    "Quality attributes stay explicit in the architecture instead of "
                    "being deferred to execution."
                ),
                recommendation=(
                    "Promote risk boundaries and implementation constraints into the "
                    "architecture review package."
                ),
                evidence=(
                    *architecture_document.implementation_constraints,
                    *mission_brief.risk_boundaries,
                )
                or ("no extra reliability constraints were declared",),
                risks=(
                    "missing constraints at this layer will surface too late during execution",
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.DELIVERY_ARCHITECT,
                summary=(
                    f"Delivery decomposition is constrained by {boundary_count} boundary rules "
                    "and explicit task decomposition rules."
                ),
                recommendation=(
                    "Keep planning downstream of architecture approval so the task tree inherits "
                    "reviewed isolation rules and never treats product-module vocabulary as the "
                    "same thing as execution-module vocabulary. Split default delivery into "
                    "isolated code, test, and documentation leaves with explicit rollback plans."
                    + (
                        " When one canonical termination contract exists, planning must also add "
                        "a cross-entry integration branch instead of relying on leaf tasks alone."
                        if termination_contract is not None
                        else ""
                    )
                ),
                evidence=(
                    *architecture_document.architecture_invariants,
                    *architecture_document.task_decomposition_rules,
                ),
                risks=(
                    "planning before approval would turn the architecture into a fake checkpoint",
                ),
            ),
            ArchitectureViewpointCard(
                role=ArchitectureRole.ARCHITECTURE_INTEGRATOR,
                summary=(
                    "Gate B must verify that approved product modules, execution modules, "
                    "interfaces, and decomposition rules stay aligned before Goal Brief "
                    "compilation."
                ),
                recommendation=(
                    "Approve only when approved product modules stay frozen, execution modules "
                    "are explicitly traceable, and module boundaries, interfaces, boundary "
                    "rules, and decomposition rules all remain inside the approved product scope."
                ),
                evidence=(
                    f"product goal: {product_document.goal}",
                    f"approved product modules: {approved_product_modules}",
                    f"execution modules: {execution_modules}",
                    *architecture_document.architecture_invariants,
                    f"recommended option: {option_memo.recommended_option}",
                    f"decision rationale: {architecture_document.decision_rationale}",
                ),
                risks=(
                    "product-to-execution mapping drift would break Gate B traceability",
                    "unreviewed interface changes would invalidate downstream branch isolation",
                    (
                        "architecture approval must freeze the reviewed module graph "
                        "before planning begins"
                    ),
                ),
                approval_verdict=ArchitectureApprovalVerdict.APPROVE,
            ),
        )

    def _build_oss_leverage_memo(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        revision_comments: tuple[str, ...],
    ) -> OssLeverageMemo:
        del mission_brief
        candidate_components = tuple(
            dict.fromkeys(
                f"module:{module}"
                for module in (option_memo.modules or product_document.recommended_modules)
            )
        )
        return OssLeverageMemo(
            decision="reuse_or_vendor_if_real_candidate_passes_review_else_rebuild",
            rationale=(
                "Architecture freeze must happen only after an explicit reuse or rebuild "
                "judgment. The current rule path preserves that gate even when no live OSS "
                "scan result is available."
            ),
            candidate_components=candidate_components,
            license_risks=("license review required before adopting external code",),
            maturity_risks=("candidate maturity must be inspected before architecture freeze",),
            extensibility_notes=(
                "preserve module boundaries so vendor or rebuild remains reversible",
                "do not let OSS leverage blur the approved module graph",
            ),
            revision_comments=revision_comments,
        )

    def _with_fallback_notice(
        self,
        bundle: ArchitectureBundle,
        error: Exception,
    ) -> ArchitectureBundle:
        notice = (
            "LLM architecture failed and ArchitectureService fell back to the rule-based "
            f"strategy. Original error: {error}"
        )
        architecture_document = bundle.architecture_document.model_copy(
            update={
                "implementation_constraints": tuple(
                    dict.fromkeys(
                        (
                            *bundle.architecture_document.implementation_constraints,
                            FALLBACK_CONSTRAINT,
                        )
                    )
                ),
                "decision_rationale": f"{notice} {bundle.architecture_document.decision_rationale}",
            }
        )
        return bundle.model_copy(
            update={
                "architecture_document": architecture_document,
            }
        )

    def _with_document_synthesis(
        self,
        bundle: ArchitectureBundle,
    ) -> ArchitectureBundle:
        cards = bundle.cards
        if not cards:
            return bundle
        if (
            bundle.architecture_document.review_synthesis
            or bundle.architecture_document.approval_recommendation is not None
            or bundle.architecture_document.review_risks
        ):
            return bundle
        integrator_card = next(
            (card for card in cards if card.role is ArchitectureRole.ARCHITECTURE_INTEGRATOR),
            None,
        )
        review_synthesis = tuple(
            dict.fromkeys(
                (
                    f"{self._role_label(card.role)}"
                    + (
                        f" [{card.approval_verdict.value}]"
                        if card.approval_verdict is not None
                        else ""
                    )
                    + f": {self._clean_review_text(card.summary)}"
                )
                for card in cards
                if self._clean_review_text(card.summary)
            )
        )
        review_risks = tuple(
            dict.fromkeys(
                self._clean_review_text(risk)
                for card in cards
                for risk in (*card.risks, *card.blocking_items, *card.must_fix_before_freeze)
                if self._clean_review_text(risk)
            )
        )
        rationale_suffix = ""
        if integrator_card is not None:
            rationale_suffix = (
                " Architecture integrator summary: "
                f"{self._clean_review_text(integrator_card.summary)} "
                + (
                    "Approval verdict: "
                    f"{integrator_card.approval_verdict.value} "
                    if integrator_card.approval_verdict is not None
                    else ""
                )
                + "Approval recommendation: "
                + f"{self._clean_review_text(integrator_card.recommendation)}"
                + (
                    " Blocking items: "
                    + " | ".join(
                        self._clean_review_text(item)
                        for item in integrator_card.blocking_items
                        if self._clean_review_text(item)
                    )
                    if integrator_card.blocking_items
                    else ""
                )
                + (
                    " Must fix before freeze: "
                    + " | ".join(
                        self._clean_review_text(item)
                        for item in integrator_card.must_fix_before_freeze
                        if self._clean_review_text(item)
                    )
                    if integrator_card.must_fix_before_freeze
                    else ""
                )
            )
        architecture_document = bundle.architecture_document.model_copy(
            update={
                "review_synthesis": review_synthesis,
                "approval_recommendation": (
                    self._format_approval_recommendation(integrator_card)
                    if integrator_card is not None
                    else None
                ),
                "review_risks": review_risks,
                "decision_rationale": (
                    f"{bundle.architecture_document.decision_rationale}{rationale_suffix}"
                ).strip(),
            }
        )
        return bundle.model_copy(update={"architecture_document": architecture_document})

    @staticmethod
    def _role_label(role: ArchitectureRole) -> str:
        return role.value.replace("_", " ").title()

    @staticmethod
    def _format_approval_recommendation(
        integrator_card: ArchitectureViewpointCard,
    ) -> str | None:
        recommendation = ArchitectureService._clean_review_text(integrator_card.recommendation)
        if not recommendation:
            return None
        if integrator_card.approval_verdict is None:
            return recommendation
        return f"{integrator_card.approval_verdict.value}: {recommendation}"

    @staticmethod
    def _clean_review_text(value: str) -> str:
        normalized = " ".join(value.replace("`", "").split())
        compiler_jargon = (
            "planning template anchor:",
            "repo_grounded_product_scope_selection",
        )
        for marker in compiler_jargon:
            normalized = normalized.replace(marker, "")
        return normalized.strip(" .")
