from __future__ import annotations

from collections import deque

from codemesh.planning.models import (
    PlanningError,
    PlanTemplate,
    PlanTemplateSelection,
    PlanTemplateSelector,
    TaskContract,
    TaskNode,
    TaskTree,
)
from codemesh.planning.selectors import DeterministicPlanTemplateSelector
from codemesh.planning.templates import build_module_plan


class PlanningService:
    def __init__(
        self,
        template_selector: PlanTemplateSelector | None = None,
    ) -> None:
        self._template_selector = template_selector or DeterministicPlanTemplateSelector()

    def build_task_tree(self, nodes: list[TaskNode]) -> TaskTree:
        if not nodes:
            raise PlanningError("task tree cannot be empty")

        node_map = self._build_node_map(nodes)
        self._validate_dependencies(node_map)
        self._validate_branch_children(node_map)
        return TaskTree(nodes=tuple(nodes))

    def build_contract(self, contract: TaskContract) -> TaskContract:
        return contract

    def execution_order(self, tree: TaskTree) -> tuple[str, ...]:
        node_map = self._build_node_map(list(tree.nodes))
        indegree = {task_id: 0 for task_id in node_map}
        dependents: dict[str, list[str]] = {task_id: [] for task_id in node_map}

        for node in tree.nodes:
            for dependency in node.depends_on:
                indegree[node.task_id] += 1
                dependents[dependency].append(node.task_id)

        queue = deque(task_id for task_id, degree in indegree.items() if degree == 0)
        ordered: list[str] = []
        while queue:
            task_id = queue.popleft()
            ordered.append(task_id)
            for dependent in dependents[task_id]:
                indegree[dependent] -= 1
                if indegree[dependent] == 0:
                    queue.append(dependent)

        if len(ordered) != len(node_map):
            raise PlanningError("task tree contains a dependency cycle")
        return tuple(ordered)

    def select_template(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
        plan_template: PlanTemplate | str | None = None,
    ) -> PlanTemplateSelection:
        if plan_template is not None:
            resolved = self._resolve_plan_template(plan_template)
            return PlanTemplateSelection(
                plan_template=resolved,
                template_reason=f"template explicitly requested via plan_template={resolved.value}",
            )
        return self._template_selector.select(
            goal=goal,
            modules=modules,
            acceptance_criteria=acceptance_criteria,
        )

    def build_foundation_plan(
        self,
        *,
        mission_id: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        goal: str,
        acceptance_criteria: tuple[str, ...],
        plan_template: PlanTemplate | str | None = None,
    ) -> tuple[TaskTree, tuple[TaskContract, ...]]:
        planned_modules = self._resolve_modules(module=module, modules=modules)
        selection = self.select_template(
            goal=goal,
            modules=planned_modules,
            acceptance_criteria=acceptance_criteria,
            plan_template=plan_template,
        )
        nodes: list[TaskNode] = []
        contracts: list[TaskContract] = []
        task_sequence = 1

        for branch_sequence, module_name in enumerate(planned_modules, start=1):
            module_nodes, module_contracts, task_sequence = build_module_plan(
                mission_id=mission_id,
                module_name=module_name,
                goal=goal,
                acceptance_criteria=acceptance_criteria,
                selection=selection,
                branch_sequence=branch_sequence,
                task_sequence=task_sequence,
            )
            nodes.extend(module_nodes)
            contracts.extend(module_contracts)

        tree = self.build_task_tree(nodes)
        return tree, tuple(contracts)

    def _resolve_modules(
        self,
        *,
        module: str | None,
        modules: tuple[str, ...] | None,
    ) -> tuple[str, ...]:
        if module is not None and modules is not None:
            raise PlanningError("foundation planning accepts either module or modules, not both")

        if module is not None:
            normalized = module.strip()
            if not normalized:
                raise PlanningError("module must not be empty")
            return (normalized,)

        if modules is None:
            raise PlanningError("foundation planning requires at least one module")

        normalized_modules = tuple(
            dict.fromkeys(item.strip() for item in modules if item.strip())
        )
        if not normalized_modules:
            raise PlanningError("modules must contain at least one non-empty module name")
        return normalized_modules

    def _resolve_plan_template(
        self,
        plan_template: PlanTemplate | str,
    ) -> PlanTemplate:
        if isinstance(plan_template, PlanTemplate):
            return plan_template
        normalized = plan_template.strip().lower()
        try:
            return PlanTemplate(normalized)
        except ValueError as exc:
            supported = ", ".join(template.value for template in PlanTemplate)
            raise PlanningError(
                f"unsupported plan_template {plan_template!r}; expected one of: {supported}"
            ) from exc

    def _build_node_map(self, nodes: list[TaskNode]) -> dict[str, TaskNode]:
        node_map: dict[str, TaskNode] = {}
        for node in nodes:
            if node.task_id in node_map:
                raise PlanningError(f"duplicate task id: {node.task_id}")
            node_map[node.task_id] = node
        return node_map

    def _validate_dependencies(self, node_map: dict[str, TaskNode]) -> None:
        for node in node_map.values():
            for dependency in node.depends_on:
                if dependency not in node_map:
                    raise PlanningError(
                        f"task {node.task_id!r} depends on missing task {dependency!r}"
                    )

    def _validate_branch_children(self, node_map: dict[str, TaskNode]) -> None:
        for node in node_map.values():
            for child in node.children:
                if child not in node_map:
                    raise PlanningError(
                        f"branch {node.task_id!r} references missing child {child!r}"
                    )
