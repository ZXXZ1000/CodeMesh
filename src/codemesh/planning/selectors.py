from __future__ import annotations

from codemesh.planning.models import PlanTemplate, PlanTemplateSelection


class DeterministicPlanTemplateSelector:
    _CLI_KEYWORDS = ("cli", "command", "shell", "terminal", "console", "argv")
    _BACKEND_KEYWORDS = (
        "crud",
        "create read update delete",
        "rest",
        "endpoint",
        "database",
        "repository",
        "persistence",
        "orm",
        "backend",
    )

    def select(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
    ) -> PlanTemplateSelection:
        goal_text = goal.lower()
        module_text = " ".join(modules).lower()
        acceptance_text = " ".join(acceptance_criteria).lower()
        combined = " ".join((goal_text, module_text, acceptance_text))
        if any(keyword in combined for keyword in self._CLI_KEYWORDS):
            return PlanTemplateSelection(
                plan_template=PlanTemplate.CLI_TOOL,
                template_reason=(
                    "deterministic selector matched CLI-oriented keywords in the "
                    "requirement or module preference"
                ),
            )
        if any(keyword in combined for keyword in self._BACKEND_KEYWORDS):
            return PlanTemplateSelection(
                plan_template=PlanTemplate.BACKEND_CRUD,
                template_reason=(
                    "deterministic selector matched backend CRUD keywords in the "
                    "requirement or module preference"
                ),
            )
        return PlanTemplateSelection(
            plan_template=PlanTemplate.LIBRARY_PACKAGE,
            template_reason=(
                "deterministic selector fell back to the conservative library "
                "package template"
            ),
        )
