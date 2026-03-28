from __future__ import annotations

from collections import deque

from codemesh.planning.models import (
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    PlanningError,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskTree,
    Traceability,
)


class PlanningService:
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

    def build_foundation_plan(
        self,
        *,
        mission_id: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        goal: str,
        acceptance_criteria: tuple[str, ...],
    ) -> tuple[TaskTree, tuple[TaskContract, ...]]:
        planned_modules = self._resolve_modules(module=module, modules=modules)
        nodes: list[TaskNode] = []
        contracts: list[TaskContract] = []
        task_sequence = 1

        for branch_sequence, module_name in enumerate(planned_modules, start=1):
            bootstrap_task_id = f"{mission_id}-T{task_sequence}"
            task_sequence += 1
            verify_task_id = f"{mission_id}-T{task_sequence}"
            task_sequence += 1
            branch_id = f"{mission_id}-B{branch_sequence}"
            process_doc_path = f"src/codemesh/{module_name}/PROCESS.md"
            readme_path = f"src/codemesh/{module_name}/README.md"
            source_path = f"src/codemesh/{module_name}/"
            tests_path = f"tests/{module_name}/"

            nodes.extend(
                (
                    TaskNode(
                        task_id=bootstrap_task_id,
                        name=f"bootstrap {module_name} module",
                        node_type=TaskNodeType.LEAF,
                    ),
                    TaskNode(
                        task_id=verify_task_id,
                        name=f"verify {module_name} module contract",
                        node_type=TaskNodeType.LEAF,
                        depends_on=(bootstrap_task_id,),
                    ),
                    TaskNode(
                        task_id=branch_id,
                        name=f"{module_name} foundation branch",
                        node_type=TaskNodeType.BRANCH,
                        children=(bootstrap_task_id, verify_task_id),
                        branch_acceptance=BranchAcceptance(
                            scope=(source_path, tests_path),
                            acceptance_checks=(
                                self._branch_smoke_command(module_name),
                            ),
                        ),
                    ),
                )
            )
            contracts.extend(
                (
                    TaskContract(
                        task_id=bootstrap_task_id,
                        title=f"bootstrap {module_name} module skeleton",
                        goal=f"bootstrap {module_name} module for mission {mission_id}",
                        module=module_name,
                        scope_description=(
                            f"Create the first implementation slice for module {module_name} "
                            "without modifying unrelated modules."
                        ),
                        outputs=(source_path,),
                        tests=(tests_path,),
                        docs=(process_doc_path, readme_path),
                        acceptance=acceptance_criteria,
                        filesystem_scope=FilesystemScope(
                            owned_paths=(source_path,),
                            readable_paths=("src/codemesh/shared/",),
                        ),
                        import_policy=ImportPolicy(),
                        traceability=Traceability(
                            option_memo_ref=f"{mission_id}:option_memo",
                            architecture_module=module_name,
                            acceptance_criteria_refs=acceptance_criteria,
                            decision_rationale=goal,
                        ),
                        execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
                    ),
                    TaskContract(
                        task_id=verify_task_id,
                        title=f"verify {module_name} module boundary",
                        goal=(
                            f"verify {module_name} module boundaries "
                            f"and tests for mission {mission_id}"
                        ),
                        module=module_name,
                        scope_description=(
                            f"Run verification-oriented work for module {module_name}, "
                            "limited to tests and documentation updates."
                        ),
                        depends_on=(bootstrap_task_id,),
                        inputs=(bootstrap_task_id,),
                        outputs=(tests_path,),
                        tests=(tests_path,),
                        docs=(process_doc_path, readme_path),
                        acceptance=acceptance_criteria,
                        filesystem_scope=FilesystemScope(
                            owned_paths=(tests_path,),
                            readable_paths=(source_path, "src/codemesh/shared/"),
                        ),
                        import_policy=ImportPolicy(),
                        traceability=Traceability(
                            option_memo_ref=f"{mission_id}:option_memo",
                            architecture_module=module_name,
                            acceptance_criteria_refs=acceptance_criteria,
                            decision_rationale=f"verify bootstrap result for {module_name}",
                        ),
                        execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
                    ),
                )
            )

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

    def _branch_smoke_command(self, module_name: str) -> str:
        return (
            "PYTHONPATH=src python3 -c "
            f"\"import importlib; importlib.import_module('codemesh.{module_name}')\""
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
