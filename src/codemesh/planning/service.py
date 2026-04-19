from __future__ import annotations

from collections import deque

from codemesh.decision import MissionBrief, OptionMemo, ProductDocument
from codemesh.planning.models import (
    ArchitectureDocument,
    ArchitectureFlowStep,
    ArchitectureModule,
    BoundaryRule,
    InterfaceContract,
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

    def build_architecture_document(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        option_memo: OptionMemo,
        modules: tuple[str, ...],
        product_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
    ) -> ArchitectureDocument:
        planned_modules = tuple(
            dict.fromkeys(module.strip() for module in modules if module.strip())
        )
        if not planned_modules:
            raise PlanningError("architecture document requires at least one module")
        approved_product_modules = tuple(
            dict.fromkeys(
                module.strip()
                for module in (
                    product_document.recommended_modules or option_memo.modules
                )
                if module.strip()
            )
        )

        selection = self.select_template(
            goal=product_document.goal,
            modules=planned_modules,
            acceptance_criteria=product_document.acceptance_criteria,
            plan_template=plan_template,
        )
        implementation_constraints = tuple(
            dict.fromkeys(
                (
                    *product_document.constraints,
                    *mission_brief.risk_boundaries,
                    f"planning template anchor: {selection.plan_template.value}",
                )
            )
        )
        return ArchitectureDocument(
            title=f"{product_document.title} Architecture",
            goal=product_document.goal,
            product_document_ref=product_document_ref,
            approved_product_modules=approved_product_modules,
            recommended_modules=planned_modules,
            module_responsibilities=tuple(
                self._build_architecture_module(module_name=module_name, goal=product_document.goal)
                for module_name in planned_modules
            ),
            data_flow=self._build_architecture_flow(planned_modules),
            interface_contracts=self._build_interface_contracts(planned_modules),
            boundary_rules=self._build_boundary_rules(),
            task_decomposition_rules=self._build_task_decomposition_rules(selection=selection),
            implementation_constraints=implementation_constraints,
            acceptance_alignment=product_document.acceptance_criteria,
            decision_rationale=(
                f"Option anchor: {option_memo.recommended_option}. "
                f"{product_document.decision_rationale} "
                f"Planning anchor: {selection.template_reason}"
            ).strip(),
        )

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
        product_document_ref: str | None = None,
        goal_brief_ref: str | None = None,
        architecture_document: ArchitectureDocument | None = None,
        architecture_document_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
    ) -> tuple[TaskTree, tuple[TaskContract, ...]]:
        planned_modules = self._resolve_modules(module=module, modules=modules)
        if architecture_document is not None:
            self._validate_modules_against_architecture(
                planned_modules=planned_modules,
                architecture_document=architecture_document,
            )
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
                product_document_ref=product_document_ref,
                goal_brief_ref=goal_brief_ref,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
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

    def _validate_modules_against_architecture(
        self,
        *,
        planned_modules: tuple[str, ...],
        architecture_document: ArchitectureDocument,
    ) -> None:
        approved_modules = set(architecture_document.recommended_modules)
        if not approved_modules:
            raise PlanningError("architecture document does not define approved modules")
        invalid_modules = tuple(
            module_name for module_name in planned_modules if module_name not in approved_modules
        )
        if invalid_modules:
            raise PlanningError(
                "modules must be approved by architecture document: "
                + ", ".join(invalid_modules)
            )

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

    def _build_architecture_module(
        self,
        *,
        module_name: str,
        goal: str,
    ) -> ArchitectureModule:
        source_root = f"src/codemesh/{module_name}/"
        test_root = f"tests/{module_name}/"
        return ArchitectureModule(
            module=module_name,
            responsibility=(
                f"Own the approved {module_name} slice for {goal} and keep delivery inside "
                "an explicit module boundary."
            ),
            owned_paths=(
                source_root,
                test_root,
                f"{source_root}README.md",
                f"{source_root}PROCESS.md",
            ),
            inputs=(
                "approved product document",
                "approved architecture document",
                "task contracts for this module only",
            ),
            outputs=(
                "module-scoped code changes",
                "module-scoped tests",
                "updated README/PROCESS evidence",
            ),
        )

    def _build_architecture_flow(
        self,
        modules: tuple[str, ...],
    ) -> tuple[ArchitectureFlowStep, ...]:
        steps = [
            ArchitectureFlowStep(
                step=1,
                source="approved product document",
                target="architecture document",
                description="Convert product intent into explicit module boundaries and contracts.",
            ),
            ArchitectureFlowStep(
                step=2,
                source="architecture document",
                target="isolated task tree",
                description=(
                    "Generate per-module branch nodes and leaf contracts from "
                    "approved boundaries."
                ),
            ),
        ]
        for index, module_name in enumerate(modules, start=3):
            steps.append(
                ArchitectureFlowStep(
                    step=index,
                    source=f"{module_name} task contracts",
                    target=f"{module_name} atomic execution",
                    description=(
                        "Run code + test + doc delivery only inside the approved "
                        f"{module_name} scope."
                    ),
                )
            )
        return tuple(steps)

    def _build_interface_contracts(
        self,
        modules: tuple[str, ...],
    ) -> tuple[InterfaceContract, ...]:
        contracts = [
            InterfaceContract(
                name="product_to_architecture",
                producer="product_document",
                consumer="architecture_document",
                contract_type="approved_design_input",
                description="Architecture work may only consume the approved product document.",
            ),
        ]
        for module_name in modules:
            contracts.append(
                InterfaceContract(
                    name=f"{module_name}_task_contract_bundle",
                    producer="architecture_document",
                    consumer=module_name,
                    contract_type="task_contract_bundle",
                    description=(
                        f"{module_name} receives goal, owned/read scopes, tests, and doc duties "
                        "through structured task contracts only."
                    ),
                )
            )
        return tuple(contracts)

    def _build_boundary_rules(self) -> tuple[BoundaryRule, ...]:
        return (
            BoundaryRule(
                rule=(
                    "Modules consume approved artifacts and task contracts, "
                    "not peer chat context."
                ),
                rationale=(
                    "Prevent agent-to-agent leakage and keep approvals as "
                    "the only truth source."
                ),
            ),
            BoundaryRule(
                rule="Every task must declare owned paths, readable paths, and forbidden scope.",
                rationale="Keep atomic executors inside a narrow context window.",
            ),
            BoundaryRule(
                rule=(
                    "Atomic executors may implement, test, and document only; "
                    "they do not redefine product or architecture."
                ),
                rationale=(
                    "Protect top-level alignment from bottom-level local "
                    "optimizations."
                ),
            ),
        )

    def _build_task_decomposition_rules(
        self,
        *,
        selection: PlanTemplateSelection,
    ) -> tuple[str, ...]:
        return (
            "Create one branch node per module before adding leaf execution tasks.",
            "Each leaf task must carry tests and PROCESS/README update duties.",
            "Parent review may consume only structured child artifacts and acceptance evidence.",
            f"Default task template anchor: {selection.plan_template.value}.",
        )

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
