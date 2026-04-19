from __future__ import annotations

from codemesh.planning.models import (
    ArchitectureDocument,
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    PlanTemplate,
    PlanTemplateSelection,
    TaskContract,
    TaskNode,
    TaskNodeType,
    Traceability,
)


def build_module_plan(
    *,
    mission_id: str,
    module_name: str,
    goal: str,
    acceptance_criteria: tuple[str, ...],
    selection: PlanTemplateSelection,
    product_document_ref: str | None = None,
    goal_brief_ref: str | None = None,
    architecture_document: ArchitectureDocument | None = None,
    architecture_document_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    if selection.plan_template == PlanTemplate.BACKEND_CRUD:
        return _build_backend_crud_plan(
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
    if selection.plan_template == PlanTemplate.CLI_TOOL:
        return _build_cli_tool_plan(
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
    return _build_library_package_plan(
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


def _build_library_package_plan(
    *,
    mission_id: str,
    module_name: str,
    goal: str,
    acceptance_criteria: tuple[str, ...],
    selection: PlanTemplateSelection,
    product_document_ref: str | None = None,
    goal_brief_ref: str | None = None,
    architecture_document: ArchitectureDocument | None = None,
    architecture_document_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    bootstrap_task_id = f"{mission_id}-T{task_sequence}"
    verify_task_id = f"{mission_id}-T{task_sequence + 1}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    nodes = (
        TaskNode(
            task_id=bootstrap_task_id,
            name=f"bootstrap {module_name} library package",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} package contract",
            node_type=TaskNodeType.LEAF,
            depends_on=(bootstrap_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="library package branch",
            child_task_ids=(bootstrap_task_id, verify_task_id),
            scope=(paths["source"], paths["tests"]),
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=bootstrap_task_id,
            title=f"bootstrap {module_name} package surface",
            goal=f"bootstrap {module_name} library package for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Create the first package slice for module {module_name} with a "
                "clear public entrypoint and no unrelated edits."
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} package boundary",
            goal=f"verify {module_name} package contract for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Verify the package boundary for module {module_name}, limited to "
                "tests and documentation adjustments."
            ),
            depends_on=(bootstrap_task_id,),
            inputs=(bootstrap_task_id,),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["tests"], paths["process"], paths["readme"]),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify package bootstrap result for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
    )
    return nodes, contracts, task_sequence + 2


def _build_backend_crud_plan(
    *,
    mission_id: str,
    module_name: str,
    goal: str,
    acceptance_criteria: tuple[str, ...],
    selection: PlanTemplateSelection,
    product_document_ref: str | None = None,
    goal_brief_ref: str | None = None,
    architecture_document: ArchitectureDocument | None = None,
    architecture_document_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    scaffold_task_id = f"{mission_id}-T{task_sequence}"
    crud_task_id = f"{mission_id}-T{task_sequence + 1}"
    verify_task_id = f"{mission_id}-T{task_sequence + 2}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    nodes = (
        TaskNode(
            task_id=scaffold_task_id,
            name=f"scaffold {module_name} backend boundary",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=crud_task_id,
            name=f"implement {module_name} crud flow",
            node_type=TaskNodeType.LEAF,
            depends_on=(scaffold_task_id,),
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} backend contract",
            node_type=TaskNodeType.LEAF,
            depends_on=(crud_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="backend crud branch",
            child_task_ids=(scaffold_task_id, crud_task_id, verify_task_id),
            scope=(paths["source"], paths["tests"]),
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=scaffold_task_id,
            title=f"scaffold {module_name} backend boundary",
            goal=f"scaffold {module_name} backend CRUD slice for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Lay down the backend boundary for module {module_name}, covering "
                "domain, service, and interface seams before CRUD behavior."
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
        _contract(
            mission_id=mission_id,
            task_id=crud_task_id,
            title=f"implement {module_name} CRUD flow",
            goal=f"implement {module_name} CRUD behavior for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Implement the create/read/update/delete flow inside module "
                f"{module_name} without leaking cross-module shortcuts."
            ),
            depends_on=(scaffold_task_id,),
            inputs=(scaffold_task_id,),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"complete CRUD implementation after scaffolding {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} backend contract",
            goal=f"verify {module_name} backend CRUD contract for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Verify API and persistence-facing behavior for module {module_name}, "
                "limited to tests and contract-level corrections."
            ),
            depends_on=(crud_task_id,),
            inputs=(crud_task_id,),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["tests"], paths["process"], paths["readme"]),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify CRUD behavior for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
    )
    return nodes, contracts, task_sequence + 3


def _build_cli_tool_plan(
    *,
    mission_id: str,
    module_name: str,
    goal: str,
    acceptance_criteria: tuple[str, ...],
    selection: PlanTemplateSelection,
    product_document_ref: str | None = None,
    goal_brief_ref: str | None = None,
    architecture_document: ArchitectureDocument | None = None,
    architecture_document_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    bootstrap_task_id = f"{mission_id}-T{task_sequence}"
    wire_task_id = f"{mission_id}-T{task_sequence + 1}"
    verify_task_id = f"{mission_id}-T{task_sequence + 2}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    nodes = (
        TaskNode(
            task_id=bootstrap_task_id,
            name=f"bootstrap {module_name} cli surface",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=wire_task_id,
            name=f"wire {module_name} command workflow",
            node_type=TaskNodeType.LEAF,
            depends_on=(bootstrap_task_id,),
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} cli contract",
            node_type=TaskNodeType.LEAF,
            depends_on=(wire_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="cli tool branch",
            child_task_ids=(bootstrap_task_id, wire_task_id, verify_task_id),
            scope=(paths["source"], paths["tests"]),
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=bootstrap_task_id,
            title=f"bootstrap {module_name} cli entrypoint",
            goal=f"bootstrap {module_name} CLI surface for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Create the CLI entry surface for module {module_name}, including "
                "explicit command boundaries and help-oriented ergonomics."
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
        _contract(
            mission_id=mission_id,
            task_id=wire_task_id,
            title=f"wire {module_name} command workflow",
            goal=f"wire {module_name} command workflow for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Implement the command execution flow for module {module_name}, "
                "including arguments, output paths, and failure feedback."
            ),
            depends_on=(bootstrap_task_id,),
            inputs=(bootstrap_task_id,),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"wire command execution after bootstrap for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} cli UX contract",
            goal=f"verify {module_name} CLI contract for mission {mission_id}",
            module_name=module_name,
            selection=selection,
            scope_description=(
                f"Verify command UX, error handling, and documentation alignment for "
                f"module {module_name}, limited to tests and contract fixes."
            ),
            depends_on=(wire_task_id,),
            inputs=(wire_task_id,),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=acceptance_criteria,
            owned_paths=(paths["tests"], paths["process"], paths["readme"]),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify CLI workflow for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
        ),
    )
    return nodes, contracts, task_sequence + 3


def _branch_smoke_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        f"\"import importlib; importlib.import_module('codemesh.{module_name}')\""
    )


def _module_paths(module_name: str) -> dict[str, str]:
    return {
        "process": f"src/codemesh/{module_name}/PROCESS.md",
        "readme": f"src/codemesh/{module_name}/README.md",
        "source": f"src/codemesh/{module_name}/",
        "tests": f"tests/{module_name}/",
    }


def _branch_node(
    *,
    branch_id: str,
    module_name: str,
    name_suffix: str,
    child_task_ids: tuple[str, ...],
    scope: tuple[str, str],
) -> TaskNode:
    return TaskNode(
        task_id=branch_id,
        name=f"{module_name} {name_suffix}",
        node_type=TaskNodeType.BRANCH,
        children=child_task_ids,
        branch_acceptance=BranchAcceptance(
            scope=scope,
            acceptance_checks=(_branch_smoke_command(module_name),),
        ),
    )


def _contract(
    *,
    mission_id: str,
    task_id: str,
    title: str,
    goal: str,
    module_name: str,
    selection: PlanTemplateSelection,
    scope_description: str,
    outputs: tuple[str, ...],
    tests: tuple[str, ...],
    docs: tuple[str, ...],
    acceptance: tuple[str, ...],
    owned_paths: tuple[str, ...],
    readable_paths: tuple[str, ...],
    forbidden_paths: tuple[str, ...],
    decision_rationale: str,
    product_document_ref: str | None = None,
    goal_brief_ref: str | None = None,
    architecture_document_ref: str | None = None,
    depends_on: tuple[str, ...] = (),
    inputs: tuple[str, ...] = (),
) -> TaskContract:
    process_doc_path = docs[0]
    return TaskContract(
        task_id=task_id,
        title=title,
        goal=goal,
        module=module_name,
        plan_template=selection.plan_template,
        template_reason=selection.template_reason,
        scope_description=scope_description,
        depends_on=depends_on,
        inputs=inputs,
        outputs=outputs,
        tests=tests,
        docs=docs,
        acceptance=acceptance,
        filesystem_scope=FilesystemScope(
            owned_paths=owned_paths,
            readable_paths=readable_paths,
            forbidden_paths=forbidden_paths,
        ),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref=f"option_memo:{mission_id}",
            mission_brief_ref=f"mission_brief:{mission_id}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            architecture_module=module_name,
            acceptance_criteria_refs=acceptance,
            decision_rationale=decision_rationale,
        ),
        execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
    )


def _forbidden_paths(
    module_name: str,
    architecture_document: ArchitectureDocument | None,
) -> tuple[str, ...]:
    if architecture_document is None:
        return ()
    return tuple(
        dict.fromkeys(
            path
            for module in architecture_document.module_responsibilities
            if module.module != module_name
            for path in module.owned_paths
        )
    )
