from __future__ import annotations

from codemesh.planning.models import PlanTemplate, PlanTemplateSelection


class DeterministicPlanTemplateSelector:
    _CLI_KEYWORDS = (
        "cli",
        "command line",
        "command-line",
        "console",
        "argv",
        "subcommand",
    )
    _BACKEND_KEYWORDS = (
        "crud",
        "create read update delete",
        "rest",
        "endpoint",
        "database",
        "persistence",
        "orm",
        "backend",
    )
    _CONTRACT_LANGUAGE_KEYWORDS = (
        "semantic",
        "semantics",
        "definition",
        "meaning",
        "baseline debt",
        "contract freeze",
        "freeze contract",
        "frozen contract",
        "shared definition",
        "reviewer rule",
        "scope drift",
        "契约",
        "语义",
        "定义",
    )
    _CONTRACT_STABILITY_KEYWORDS = (
        "freeze",
        "boundary",
        "scope drift",
        "reviewer rule",
        "shared definition",
        "explicit",
        "frozen",
        "边界",
        "冻结",
    )

    def select(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
    ) -> PlanTemplateSelection:
        goal_text = goal.lower()
        acceptance_text = " ".join(acceptance_criteria).lower()
        combined = " ".join((goal_text, acceptance_text))
        backend_hits = sum(1 for keyword in self._BACKEND_KEYWORDS if keyword in combined)
        has_contract_language = any(
            keyword in combined for keyword in self._CONTRACT_LANGUAGE_KEYWORDS
        )
        has_contract_stability = any(
            keyword in combined for keyword in self._CONTRACT_STABILITY_KEYWORDS
        )
        if any(keyword in combined for keyword in self._CLI_KEYWORDS):
            return PlanTemplateSelection(
                plan_template=PlanTemplate.CLI_TOOL,
                template_reason=(
                    "Goal and acceptance criteria point to a command-line workflow, "
                    "so planning uses the CLI-focused delivery pattern."
                ),
            )
        if has_contract_language and has_contract_stability and backend_hits < 2:
            return PlanTemplateSelection(
                plan_template=PlanTemplate.CONTRACT_FREEZE,
                template_reason=(
                    "Goal and acceptance criteria emphasize one frozen definition, "
                    "boundary preservation, or reviewer-enforced contract stability, "
                    "so planning uses the contract-freeze delivery pattern."
                ),
            )
        if backend_hits:
            return PlanTemplateSelection(
                plan_template=PlanTemplate.BACKEND_CRUD,
                template_reason=(
                    "Goal and acceptance criteria point to explicit data and API "
                    "operations, so planning uses the backend CRUD delivery pattern."
                ),
            )
        return PlanTemplateSelection(
            plan_template=PlanTemplate.LIBRARY_PACKAGE,
            template_reason=(
                "Goal did not require a CLI or backend CRUD shape, so planning keeps "
                "the conservative module-package delivery pattern."
            ),
        )
