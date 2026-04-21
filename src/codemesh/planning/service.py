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
    ProductExecutionMapping,
    ProductExecutionMappingEntry,
    ProductExecutionMappingStatus,
    TaskContract,
    TaskNode,
    TaskTree,
)
from codemesh.planning.selectors import DeterministicPlanTemplateSelector
from codemesh.planning.templates import (
    build_contract_freeze_integration_branch,
    build_cross_entry_integration_branch,
    build_module_plan,
)
from codemesh.shared.types import (
    TerminationContract,
    TerminationKind,
    TerminationObservation,
    TerminationSignal,
)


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
        termination_contract = self._build_termination_contract(
            product_document=product_document,
            mission_brief=mission_brief,
            modules=planned_modules,
        )
        implementation_constraints = tuple(
            dict.fromkeys(
                (
                    *product_document.constraints,
                    *mission_brief.risk_boundaries,
                )
            )
        )
        return ArchitectureDocument(
            title=f"{product_document.title} Architecture",
            goal=product_document.goal,
            product_document_ref=product_document_ref,
            approved_product_modules=approved_product_modules,
            recommended_modules=planned_modules,
            termination_contract=termination_contract,
            module_responsibilities=tuple(
                self._build_architecture_module(
                    module_name=module_name,
                    goal=product_document.goal,
                    approved_product_modules=approved_product_modules,
                    selection=selection,
                    termination_contract=termination_contract,
                )
                for module_name in planned_modules
            ),
            data_flow=self._build_architecture_flow(
                planned_modules,
                termination_contract=termination_contract,
            ),
            interface_contracts=self._build_interface_contracts(
                planned_modules,
                termination_contract=termination_contract,
            ),
            boundary_rules=self._build_boundary_rules(termination_contract=termination_contract),
            architecture_invariants=self._build_architecture_invariants(
                approved_product_modules=approved_product_modules,
                planned_modules=planned_modules,
                termination_contract=termination_contract,
            ),
            task_decomposition_rules=self._build_task_decomposition_rules(
                selection=selection,
                termination_contract=termination_contract,
            ),
            implementation_constraints=implementation_constraints,
            acceptance_alignment=product_document.acceptance_criteria,
            decision_rationale=(
                f"Option anchor: {option_memo.recommended_option}. "
                f"{product_document.decision_rationale} "
                f"Delivery pattern: {selection.template_reason}"
            ).strip(),
        )

    def build_product_execution_mapping(
        self,
        *,
        architecture_document: ArchitectureDocument,
        product_document_ref: str | None = None,
        architecture_document_ref: str | None = None,
    ) -> ProductExecutionMapping:
        approved_product_modules = tuple(
            dict.fromkeys(
                module.strip()
                for module in architecture_document.approved_product_modules
                if module.strip()
            )
        )
        responsibility_index = {
            module.module: module
            for module in architecture_document.module_responsibilities
            if module.module.strip()
        }
        execution_modules = tuple(
            dict.fromkeys(
                module_name.strip()
                for module_name in (
                    *architecture_document.recommended_modules,
                    *tuple(responsibility_index),
                )
                if module_name.strip()
            )
        )
        if not execution_modules:
            raise PlanningError("product execution mapping requires at least one execution module")

        entries: list[ProductExecutionMappingEntry] = []
        covered_product_modules: set[str] = set()
        for module_name in execution_modules:
            responsibility = responsibility_index.get(module_name)
            product_scope_refs = (
                responsibility.product_scope_refs
                if responsibility is not None and responsibility.product_scope_refs
                else ((module_name,) if module_name in approved_product_modules else ())
            )
            if product_scope_refs:
                covered_product_modules.update(product_scope_refs)
            if product_scope_refs == (module_name,):
                status = ProductExecutionMappingStatus.DIRECT
                rationale = (
                    f"execution module {module_name} matches the approved product module name"
                )
            elif product_scope_refs:
                status = ProductExecutionMappingStatus.EXPLICIT
                rationale = (
                    f"execution module {module_name} is explicitly mapped to approved product "
                    f"modules {', '.join(product_scope_refs)}"
                )
            else:
                status = ProductExecutionMappingStatus.UNMAPPED
                rationale = (
                    f"execution module {module_name} has no explicit product-scope mapping yet"
                )
            entries.append(
                ProductExecutionMappingEntry(
                    execution_module=module_name,
                    product_scope_refs=product_scope_refs,
                    status=status,
                    rationale=rationale,
                )
            )

        uncovered_product_modules = tuple(
            module_name
            for module_name in approved_product_modules
            if module_name not in covered_product_modules
        )
        mapped_execution_count = sum(1 for entry in entries if entry.product_scope_refs)
        if mapped_execution_count == len(entries) and not uncovered_product_modules:
            summary = "all execution modules are explicitly traceable to approved product modules"
        else:
            summary = (
                "traceability is partial: "
                f"{mapped_execution_count}/{len(entries)} execution modules are mapped"
            )
        return ProductExecutionMapping(
            product_document_ref=product_document_ref or architecture_document.product_document_ref,
            architecture_document_ref=architecture_document_ref,
            approved_product_modules=approved_product_modules,
            execution_modules=execution_modules,
            entries=tuple(entries),
            uncovered_product_modules=uncovered_product_modules,
            summary=summary,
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
        product_execution_mapping_ref: str | None = None,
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
        if plan_template is None:
            selection = self._align_selection_with_architecture(
                selection=selection,
                architecture_document=architecture_document,
        )
        nodes: list[TaskNode] = []
        contracts: list[TaskContract] = []
        task_sequence = 1
        module_barrier_task_ids: list[str] = []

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
                product_execution_mapping_ref=product_execution_mapping_ref,
                branch_sequence=branch_sequence,
                task_sequence=task_sequence,
            )
            nodes.extend(module_nodes)
            contracts.extend(module_contracts)
            module_barrier_task_ids.append(module_contracts[-1].task_id)

        next_branch_sequence = len(planned_modules) + 1
        integration_branch = build_cross_entry_integration_branch(
            mission_id=mission_id,
            branch_sequence=next_branch_sequence,
            verify_task_ids=tuple(module_barrier_task_ids),
            architecture_document=architecture_document,
            module_names=planned_modules,
        )
        if integration_branch is not None:
            nodes.append(integration_branch)
            next_branch_sequence += 1
        contract_freeze_branch = build_contract_freeze_integration_branch(
            mission_id=mission_id,
            branch_sequence=next_branch_sequence,
            verify_task_ids=tuple(module_barrier_task_ids),
            module_names=planned_modules,
            selection=selection,
        )
        if contract_freeze_branch is not None:
            nodes.append(contract_freeze_branch)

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

    def _align_selection_with_architecture(
        self,
        *,
        selection: PlanTemplateSelection,
        architecture_document: ArchitectureDocument | None,
    ) -> PlanTemplateSelection:
        if architecture_document is None:
            return selection
        architecture_text = " ".join(
            (
                architecture_document.approval_recommendation or "",
                architecture_document.decision_rationale,
                *architecture_document.task_decomposition_rules,
                *architecture_document.review_synthesis,
            )
        ).lower()
        contract_freeze_signals = (
            "contract-freeze",
            "contract freeze",
            "semantic contract",
            "frozen contract",
            "freeze one shared",
        )
        if (
            selection.plan_template is not PlanTemplate.CONTRACT_FREEZE
            and any(signal in architecture_text for signal in contract_freeze_signals)
        ):
            return PlanTemplateSelection(
                plan_template=PlanTemplate.CONTRACT_FREEZE,
                template_reason=(
                    "Approved architecture explicitly asks for a contract-freeze "
                    "decomposition, so planning aligns the task tree to that delivery pattern."
                ),
            )
        return selection

    def _build_architecture_module(
        self,
        *,
        module_name: str,
        goal: str,
        approved_product_modules: tuple[str, ...],
        selection: PlanTemplateSelection,
        termination_contract: TerminationContract | None,
    ) -> ArchitectureModule:
        source_root = f"src/codemesh/{module_name}/"
        test_root = f"tests/{module_name}/"
        owned_paths = [
            source_root,
            test_root,
            f"{source_root}README.md",
            f"{source_root}PROCESS.md",
        ]
        responsibility = (
            f"Own the approved {module_name} slice for {goal} and keep delivery inside "
            "an explicit module boundary."
        )
        inputs = [
            "approved product document",
            "approved architecture document",
            "task contracts for this module only",
        ]
        outputs = [
            "module-scoped code changes",
            "module-scoped tests",
            "updated README/PROCESS evidence",
        ]
        if selection.plan_template is PlanTemplate.CLI_TOOL:
            owned_paths.extend(("README.md", "USAGE.md", "examples/"))
            responsibility = (
                f"Own the approved {module_name} slice for {goal}, including the module "
                "implementation, CLI-facing repo-root docs, and shipped examples, and keep "
                "delivery inside one explicit module boundary."
            )
            outputs.insert(2, "repo-root product docs and shipped examples")
        if termination_contract is not None:
            inputs.append("canonical unified termination contract")
            if module_name == "missions":
                responsibility = (
                    "Produce the canonical termination signal for completed and "
                    "review_completed transitions without inventing a parallel completion model."
                )
                outputs.insert(0, "canonical termination signal emission")
            elif module_name == "api":
                responsibility = (
                    "Expose the canonical termination signal through mission APIs and review "
                    "packets without renaming or forking completion semantics."
                )
                outputs.insert(0, "direct API termination observations")
            elif module_name == "shell":
                responsibility = (
                    "Surface the canonical termination signal directly to operators without "
                    "shell-local interpretation forks."
                )
                outputs.insert(0, "direct shell termination observations")
            elif module_name == "observability":
                responsibility = (
                    "Record the canonical termination signal with stable source and evidence "
                    "references for auditability."
                )
                outputs.insert(0, "structured termination observations")
        return ArchitectureModule(
            module=module_name,
            responsibility=responsibility,
            owned_paths=tuple(dict.fromkeys(owned_paths)),
            inputs=tuple(inputs),
            outputs=tuple(outputs),
            product_scope_refs=(module_name,) if module_name in approved_product_modules else (),
        )

    def _build_architecture_flow(
        self,
        modules: tuple[str, ...],
        *,
        termination_contract: TerminationContract | None,
    ) -> tuple[ArchitectureFlowStep, ...]:
        steps = [
            ArchitectureFlowStep(
                step=1,
                source="approved product document",
                target="architecture document",
                description="Convert product intent into explicit module boundaries and contracts.",
            ),
        ]
        next_step = 2
        if termination_contract is not None:
            steps.extend(
                (
                    ArchitectureFlowStep(
                        step=next_step,
                        source="architecture document",
                        target="unified termination contract",
                        description=(
                            "Freeze one canonical termination schema so completed and "
                            "review_completed stay inside the same reviewed contract."
                        ),
                    ),
                    ArchitectureFlowStep(
                        step=next_step + 1,
                        source="missions lifecycle",
                        target="unified termination contract",
                        description=(
                            "Produce the canonical terminal fact before downstream surfaces "
                            "read or render completion."
                        ),
                    ),
                )
            )
            next_step += 2
            for target_surface in ("api", "shell", "observability"):
                if target_surface in modules:
                    steps.append(
                        ArchitectureFlowStep(
                            step=next_step,
                            source="unified termination contract",
                            target=target_surface,
                            description=(
                                "Consume the same canonical termination fact directly instead of "
                                "reconstructing completion through polling or local heuristics."
                            ),
                        )
                    )
                    next_step += 1
        steps.append(
            ArchitectureFlowStep(
                step=next_step,
                source="architecture document",
                target="isolated task tree",
                description=(
                    "Generate per-module branch nodes, leaf contracts, and any required "
                    "cross-entry integration branch from approved boundaries, then split "
                    "leaf work into code, test, and documentation evidence."
                ),
            )
        )
        next_step += 1
        for module_name in modules:
            steps.append(
                ArchitectureFlowStep(
                    step=next_step,
                    source=f"{module_name} task contracts",
                    target=f"{module_name} atomic execution",
                    description=(
                        "Run code + test + doc delivery only inside the approved "
                        f"{module_name} scope."
                    ),
                )
            )
            next_step += 1
        return tuple(steps)

    def _build_interface_contracts(
        self,
        modules: tuple[str, ...],
        *,
        termination_contract: TerminationContract | None,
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
        if termination_contract is not None:
            contracts.extend(
                (
                    InterfaceContract(
                        name=termination_contract.contract_name,
                        producer="architecture_document",
                        consumer="api, missions, shell, observability",
                        contract_type="canonical_runtime_contract",
                        description=(
                            "The approved architecture freezes one canonical termination "
                            "contract before planning or execution can fork completion semantics."
                        ),
                    ),
                    InterfaceContract(
                        name="missions_to_unified_termination_contract",
                        producer="missions",
                        consumer=termination_contract.contract_name,
                        contract_type="termination_signal",
                        description=(
                            "missions emits the canonical terminal signal with stable kind, "
                            "status, source_ref, and evidence_ref fields."
                        ),
                    ),
                )
            )
            for module_name in ("api", "shell", "observability"):
                if module_name not in modules:
                    continue
                contracts.append(
                    InterfaceContract(
                        name=f"unified_termination_contract_to_{module_name}",
                        producer=termination_contract.contract_name,
                        consumer=module_name,
                        contract_type="termination_observation",
                        description=(
                            f"{module_name} must consume the canonical termination fact directly "
                            "instead of inventing local completion semantics."
                        ),
                    )
                )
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

    def _build_boundary_rules(
        self,
        *,
        termination_contract: TerminationContract | None,
    ) -> tuple[BoundaryRule, ...]:
        rules = [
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
        ]
        if termination_contract is not None:
            rules.append(
                BoundaryRule(
                    rule=(
                        "completed and review_completed must remain terminal kinds inside the "
                        "shared unified termination contract."
                    ),
                    rationale=(
                        "Prevents api, missions, shell, and observability from forking "
                        "separate completion semantics."
                    ),
                )
            )
        return tuple(rules)

    def _build_architecture_invariants(
        self,
        *,
        approved_product_modules: tuple[str, ...],
        planned_modules: tuple[str, ...],
        termination_contract: TerminationContract | None,
    ) -> tuple[str, ...]:
        invariants = [
            "approved product modules remain the frozen scope vocabulary for Gate B approval",
            (
                "every execution module must stay explicitly traceable to one "
                "or more approved product modules"
            ),
            (
                "cross-module coordination may happen only through explicit "
                "interface contracts and approved artifacts"
            ),
            (
                "planning must split module work into isolated leaf contracts "
                "instead of free-form executor scope"
            ),
        ]
        if termination_contract is not None:
            invariants.append(
                "all affected surfaces must preserve one canonical termination "
                "contract without local semantic forks"
            )
        if approved_product_modules and planned_modules != approved_product_modules:
            invariants.append(
                "execution-module vocabulary may differ from product-module "
                "vocabulary only when explicit mapping is recorded"
            )
        return tuple(dict.fromkeys(invariants))

    def _build_task_decomposition_rules(
        self,
        *,
        selection: PlanTemplateSelection,
        termination_contract: TerminationContract | None,
    ) -> tuple[str, ...]:
        rules = [
            "Create one branch node per module before adding leaf execution tasks.",
            (
                "Split each module branch into narrow leaf contracts with one primary concern "
                "(contract, implement, verify, or document) instead of one omnibus task."
            ),
            (
                "Parent review may consume only structured child artifacts, rollback plans, "
                "and acceptance evidence."
            ),
            "Default task decomposition pattern: "
            + self._describe_plan_template(selection.plan_template),
        ]
        if selection.plan_template is PlanTemplate.CONTRACT_FREEZE:
            rules.extend(
                (
                    "Use the contract-freeze pattern: freeze one canonical definition first, "
                    "propagate it through module-local code/docs/tests, then verify wording "
                    "and boundary evidence.",
                    "When more than one module carries the same frozen contract, add an "
                    "explicit cross-module contract alignment branch before upward review.",
                )
            )
        if termination_contract is not None:
            rules.extend(
                (
                    "When a canonical termination contract exists, every leaf task must cite "
                    "its local responsibility under that contract instead of copying mission "
                    "acceptance verbatim.",
                    "Add one explicit cross-entry integration branch whenever multiple surfaces "
                    "must share the same canonical termination fact.",
                )
            )
        return tuple(rules)

    @staticmethod
    def _describe_plan_template(plan_template: PlanTemplate) -> str:
        if plan_template is PlanTemplate.CLI_TOOL:
            return "CLI-focused delivery pattern."
        if plan_template is PlanTemplate.CONTRACT_FREEZE:
            return "contract-freeze delivery pattern."
        if plan_template is PlanTemplate.BACKEND_CRUD:
            return "backend CRUD delivery pattern."
        return "contract-aware module delivery pattern with isolated code/test/doc leaves."

    def _build_termination_contract(
        self,
        *,
        product_document: ProductDocument,
        mission_brief: MissionBrief,
        modules: tuple[str, ...],
    ) -> TerminationContract | None:
        required_surfaces = {"api", "missions", "shell", "observability"}
        if not required_surfaces.issubset(set(modules)):
            return None
        anchor_text = " ".join(
            (
                product_document.goal,
                product_document.problem_statement,
                product_document.target_outcome,
                product_document.user_value,
                product_document.decision_rationale,
                *product_document.acceptance_criteria,
                *product_document.constraints,
                *mission_brief.acceptance_criteria,
                *mission_brief.risk_boundaries,
            )
        ).lower()
        keywords = (
            "termination",
            "completion",
            "completed",
            "approval",
            "review_completed",
            "polling",
            "终止",
            "完成",
            "审批",
            "轮询",
            "hook",
        )
        if not any(keyword in anchor_text for keyword in keywords):
            return None
        return TerminationContract(
            summary=(
                "One canonical termination contract governs how api, missions, shell, and "
                "observability detect the end of execution and the end of approved review."
            ),
            kind_relationship=(
                "completed and review_completed are two terminal kinds under the same "
                "unified termination contract; review_completed must not fork a separate "
                "completion model."
            ),
            canonical_fields=(
                "mission_id",
                "kind",
                "status",
                "source_ref",
                "evidence_ref",
            ),
            terminal_kinds=(
                TerminationKind.COMPLETED,
                TerminationKind.REVIEW_COMPLETED,
            ),
            signals=(
                TerminationSignal(
                    name="mission:completed",
                    kind=TerminationKind.COMPLETED,
                    status="completed",
                    source_ref="missions.timeline",
                    evidence_ref="execution_reports",
                    description=(
                        "Canonical terminal signal for implementation completion before "
                        "governance review closes."
                    ),
                ),
                TerminationSignal(
                    name="review:completed",
                    kind=TerminationKind.REVIEW_COMPLETED,
                    status="completed",
                    source_ref="governance.upward_review_chain",
                    evidence_ref="upward_review_chain",
                    description=(
                        "Canonical terminal signal for review-completed approval closure."
                    ),
                ),
            ),
            observations=(
                TerminationObservation(
                    surface="missions",
                    direct_fact=(
                        "missions produces the canonical termination fact before downstream "
                        "surfaces consume it."
                    ),
                    supported_kinds=(
                        TerminationKind.COMPLETED,
                        TerminationKind.REVIEW_COMPLETED,
                    ),
                    source_ref="missions.timeline",
                    evidence_ref="execution_reports, upward_review_chain",
                ),
                TerminationObservation(
                    surface="api",
                    direct_fact=(
                        "api exposes the canonical termination fact through mission payloads "
                        "and gate packets."
                    ),
                    supported_kinds=(
                        TerminationKind.COMPLETED,
                        TerminationKind.REVIEW_COMPLETED,
                    ),
                    source_ref="api.mission_payloads",
                    evidence_ref="mission_snapshot, gate packets",
                ),
                TerminationObservation(
                    surface="shell",
                    direct_fact=(
                        "shell renders the canonical termination fact directly to operators "
                        "without local status inference."
                    ),
                    supported_kinds=(
                        TerminationKind.COMPLETED,
                        TerminationKind.REVIEW_COMPLETED,
                    ),
                    source_ref="shell.mission_inspector",
                    evidence_ref="interactive mission read surface",
                ),
                TerminationObservation(
                    surface="observability",
                    direct_fact=(
                        "observability records the canonical termination fact with source and "
                        "evidence references for auditability."
                    ),
                    supported_kinds=(
                        TerminationKind.COMPLETED,
                        TerminationKind.REVIEW_COMPLETED,
                    ),
                    source_ref="observability.timeline_and_logs",
                    evidence_ref="timeline events, structured logs",
                ),
            ),
            polling_policy=(
                "Polling may confirm lagging state, but it is diagnostic fallback only and "
                "never the primary termination source."
            ),
            evidence_policy=(
                "Every direct termination observation must preserve the canonical fields and "
                "link back to stable source_ref and evidence_ref values."
            ),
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
