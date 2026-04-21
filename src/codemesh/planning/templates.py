from __future__ import annotations

from pathlib import Path

from codemesh.planning.models import (
    ArchitectureDocument,
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    PlanTemplate,
    PlanTemplateSelection,
    RollbackPlan,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskPhase,
    Traceability,
)
from codemesh.shared.types import (
    TerminationContract,
    TerminationKind,
    TerminationObservation,
    TerminationSignal,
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
    product_execution_mapping_ref: str | None = None,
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
            product_execution_mapping_ref=product_execution_mapping_ref,
            branch_sequence=branch_sequence,
            task_sequence=task_sequence,
        )
    if selection.plan_template == PlanTemplate.CONTRACT_FREEZE:
        return _build_contract_freeze_plan(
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
            product_execution_mapping_ref=product_execution_mapping_ref,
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
        product_execution_mapping_ref=product_execution_mapping_ref,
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
    product_execution_mapping_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    implement_task_id = f"{mission_id}-T{task_sequence}"
    verify_task_id = f"{mission_id}-T{task_sequence + 1}"
    document_task_id = f"{mission_id}-T{task_sequence + 2}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    branch_acceptance_checks = _branch_acceptance_checks(
        module_name,
        architecture_document,
        selection,
    )
    nodes = (
        TaskNode(
            task_id=implement_task_id,
            name=f"implement {module_name} approved slice",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} contract evidence",
            node_type=TaskNodeType.LEAF,
            depends_on=(implement_task_id,),
        ),
        TaskNode(
            task_id=document_task_id,
            name=f"document {module_name} delivery evidence",
            node_type=TaskNodeType.LEAF,
            depends_on=(verify_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="approved slice branch",
            child_task_ids=(implement_task_id, verify_task_id, document_task_id),
            scope=(paths["source"], paths["tests"]),
            acceptance_checks=branch_acceptance_checks,
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=implement_task_id,
            title=f"implement {module_name} approved slice",
            goal=(
                f"implement the approved {module_name} feature slice for mission "
                f"{mission_id}: {goal}"
            ),
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
            selection=selection,
            scope_description=(
                f"Implement the approved mission goal inside module {module_name} "
                f"without inventing new top-level surfaces or unrelated scaffolding. "
                f"Mission focus: {goal}"
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_leaf_acceptance(
                module_name=module_name,
                verify_phase=False,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["source"],),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} contract evidence",
            goal=(
                f"verify the approved {module_name} feature slice for mission "
                f"{mission_id}: {goal}"
            ),
            module_name=module_name,
            phase=TaskPhase.VERIFY,
            selection=selection,
            scope_description=(
                f"Verify the implemented {module_name} feature slice with tests and "
                f"acceptance-only evidence. If source fixes are needed, send work back "
                f"instead of widening this leaf. Mission focus: {goal}"
            ),
            depends_on=(implement_task_id,),
            inputs=(implement_task_id,),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_leaf_acceptance(
                module_name=module_name,
                verify_phase=True,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["tests"],),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify package bootstrap result for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=document_task_id,
            title=f"document {module_name} delivery evidence",
            goal=(
                f"document the approved {module_name} delivery evidence for mission "
                f"{mission_id}: {goal}"
            ),
            module_name=module_name,
            phase=TaskPhase.DOCUMENT,
            selection=selection,
            scope_description=(
                f"Record the verified {module_name} delivery bundle in README and PROCESS "
                f"without reopening implementation scope. Mission focus: {goal}"
            ),
            depends_on=(verify_task_id,),
            inputs=(verify_task_id,),
            outputs=(paths["process"], paths["readme"]),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_documentation_leaf_acceptance(
                module_name=module_name,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["process"], paths["readme"]),
            readable_paths=(paths["source"], paths["tests"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"document verified delivery evidence for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
    )
    return nodes, contracts, task_sequence + 3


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
    product_execution_mapping_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    scaffold_task_id = f"{mission_id}-T{task_sequence}"
    crud_task_id = f"{mission_id}-T{task_sequence + 1}"
    verify_task_id = f"{mission_id}-T{task_sequence + 2}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    branch_acceptance_checks = _branch_acceptance_checks(
        module_name,
        architecture_document,
        selection,
    )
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
            acceptance_checks=branch_acceptance_checks,
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=scaffold_task_id,
            title=f"scaffold {module_name} backend boundary",
            goal=f"scaffold {module_name} backend CRUD slice for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.CONTRACT,
            selection=selection,
            scope_description=(
                f"Lay down the backend boundary for module {module_name}, covering "
                "domain, service, and interface seams before CRUD behavior."
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_leaf_acceptance(
                module_name=module_name,
                verify_phase=False,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["source"], paths["tests"]),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=crud_task_id,
            title=f"implement {module_name} CRUD flow",
            goal=f"implement {module_name} CRUD behavior for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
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
            acceptance=_leaf_acceptance(
                module_name=module_name,
                verify_phase=False,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["source"], paths["tests"]),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"complete CRUD implementation after scaffolding {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} backend contract",
            goal=f"verify {module_name} backend CRUD contract for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.VERIFY,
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
            acceptance=_leaf_acceptance(
                module_name=module_name,
                verify_phase=True,
                mission_acceptance=acceptance_criteria,
                architecture_document=architecture_document,
            ),
            owned_paths=(paths["tests"], paths["process"], paths["readme"]),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify CRUD behavior for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
    )
    return nodes, contracts, task_sequence + 3


def _build_contract_freeze_plan(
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
    product_execution_mapping_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    freeze_task_id = f"{mission_id}-T{task_sequence}"
    propagate_task_id = f"{mission_id}-T{task_sequence + 1}"
    verify_task_id = f"{mission_id}-T{task_sequence + 2}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    branch_acceptance_checks = _branch_acceptance_checks(
        module_name,
        architecture_document,
        selection,
    )
    nodes = (
        TaskNode(
            task_id=freeze_task_id,
            name=f"freeze {module_name} contract anchor",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=propagate_task_id,
            name=f"propagate {module_name} contract through local surfaces",
            node_type=TaskNodeType.LEAF,
            depends_on=(freeze_task_id,),
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} contract evidence",
            node_type=TaskNodeType.LEAF,
            depends_on=(propagate_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="contract freeze branch",
            child_task_ids=(freeze_task_id, propagate_task_id, verify_task_id),
            scope=(paths["source"], paths["tests"]),
            acceptance_checks=branch_acceptance_checks,
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=freeze_task_id,
            title=f"freeze {module_name} contract anchor",
            goal=f"freeze the approved {module_name} contract anchor for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.CONTRACT,
            selection=selection,
            scope_description=(
                f"Freeze one canonical contract statement and one boundary rule for "
                f"module {module_name} before any broader local propagation. "
                f"Mission focus: {goal}"
            ),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_contract_freeze_leaf_acceptance(
                module_name=module_name,
                verify_phase=False,
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=(paths["source"], paths["tests"]),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"freeze the canonical {module_name} contract before propagation",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=propagate_task_id,
            title=f"propagate {module_name} contract through local surfaces",
            goal=(
                f"propagate the frozen {module_name} contract through local surfaces "
                f"for mission {mission_id}"
            ),
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
            selection=selection,
            scope_description=(
                f"Apply the frozen {module_name} contract consistently across local "
                "implementation, documentation, and tests without widening module scope. "
                f"Mission focus: {goal}"
            ),
            depends_on=(freeze_task_id,),
            inputs=(freeze_task_id,),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_contract_freeze_leaf_acceptance(
                module_name=module_name,
                verify_phase=False,
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=(paths["source"], paths["tests"]),
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=(
                f"propagate the frozen contract through {module_name} local surfaces"
            ),
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} contract evidence",
            goal=f"verify the frozen {module_name} contract evidence for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.VERIFY,
            selection=selection,
            scope_description=(
                f"Verify canonical contract wording, boundary evidence, and module-local "
                f"consistency for {module_name}, limited to tests and contract fixes."
            ),
            depends_on=(propagate_task_id,),
            inputs=(propagate_task_id,),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=(paths["process"], paths["readme"]),
            acceptance=_contract_freeze_leaf_acceptance(
                module_name=module_name,
                verify_phase=True,
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=(paths["tests"], paths["process"], paths["readme"]),
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify canonical wording and boundary evidence for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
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
    product_execution_mapping_ref: str | None = None,
    branch_sequence: int,
    task_sequence: int,
) -> tuple[tuple[TaskNode, ...], tuple[TaskContract, ...], int]:
    bootstrap_task_id = f"{mission_id}-T{task_sequence}"
    parse_task_id = f"{mission_id}-T{task_sequence + 1}"
    workflow_task_id = f"{mission_id}-T{task_sequence + 2}"
    bundle_task_id = f"{mission_id}-T{task_sequence + 3}"
    verify_task_id = f"{mission_id}-T{task_sequence + 4}"
    document_task_id = f"{mission_id}-T{task_sequence + 5}"
    branch_id = f"{mission_id}-B{branch_sequence}"
    paths = _module_paths(module_name)
    product_paths = _cli_tool_product_paths()
    branch_scope = _cli_tool_owned_paths(module_name)
    bootstrap_owned_paths = (
        paths["source"],
        product_paths["package_init"],
        product_paths["pyproject"],
    )
    parse_owned_paths = (paths["source"],)
    workflow_owned_paths = (paths["source"],)
    bundle_owned_paths = (
        product_paths["project_readme"],
        product_paths["usage"],
        product_paths["examples"],
    )
    verify_owned_paths = (paths["tests"],)
    document_owned_paths = (paths["process"], paths["readme"])
    docs = (
        paths["process"],
        paths["readme"],
        product_paths["project_readme"],
        product_paths["usage"],
    )
    forbidden_paths = _forbidden_paths(module_name, architecture_document)
    branch_acceptance_checks = _branch_acceptance_checks(
        module_name,
        architecture_document,
        selection,
    )
    nodes = (
        TaskNode(
            task_id=bootstrap_task_id,
            name=f"bootstrap {module_name} cli product bundle",
            node_type=TaskNodeType.LEAF,
        ),
        TaskNode(
            task_id=parse_task_id,
            name=f"implement {module_name} cli argument surface",
            node_type=TaskNodeType.LEAF,
            depends_on=(bootstrap_task_id,),
        ),
        TaskNode(
            task_id=workflow_task_id,
            name=f"wire {module_name} command workflow",
            node_type=TaskNodeType.LEAF,
            depends_on=(parse_task_id,),
        ),
        TaskNode(
            task_id=bundle_task_id,
            name=f"ship {module_name} cli product docs and examples",
            node_type=TaskNodeType.LEAF,
            depends_on=(workflow_task_id,),
        ),
        TaskNode(
            task_id=verify_task_id,
            name=f"verify {module_name} cli shipped bundle",
            node_type=TaskNodeType.LEAF,
            depends_on=(workflow_task_id, bundle_task_id),
        ),
        TaskNode(
            task_id=document_task_id,
            name=f"document {module_name} cli delivery evidence",
            node_type=TaskNodeType.LEAF,
            depends_on=(verify_task_id,),
        ),
        _branch_node(
            branch_id=branch_id,
            module_name=module_name,
            name_suffix="cli tool branch",
            child_task_ids=(
                bootstrap_task_id,
                parse_task_id,
                workflow_task_id,
                bundle_task_id,
                verify_task_id,
                document_task_id,
            ),
            scope=branch_scope,
            acceptance_checks=branch_acceptance_checks,
        ),
    )
    contracts = (
        _contract(
            mission_id=mission_id,
            task_id=bootstrap_task_id,
            title=f"bootstrap {module_name} cli product bundle",
            goal=f"bootstrap {module_name} CLI product bundle for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.CONTRACT,
            selection=selection,
            scope_description=(
                f"Create the empty-folder CLI product bundle for module {module_name}, "
                "including the module package root, top-level package export, and "
                "packaging metadata before command behavior is implemented."
            ),
            outputs=(
                paths["source"],
                product_paths["package_init"],
                product_paths["pyproject"],
            ),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="bootstrap",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=bootstrap_owned_paths,
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=goal,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=parse_task_id,
            title=f"implement {module_name} cli argument surface",
            goal=f"implement {module_name} CLI argument surface for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
            selection=selection,
            scope_description=(
                f"Implement the command parser and entrypoint wiring for module "
                f"{module_name} without widening beyond one console surface."
            ),
            depends_on=(bootstrap_task_id,),
            inputs=(bootstrap_task_id,),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="argument_surface",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=parse_owned_paths,
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"implement command parser after bootstrap for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=workflow_task_id,
            title=f"wire {module_name} command workflow",
            goal=f"wire {module_name} command workflow for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
            selection=selection,
            scope_description=(
                f"Implement command execution flow, output path handling, and "
                f"failure feedback for module {module_name} inside the approved CLI bundle."
            ),
            depends_on=(parse_task_id,),
            inputs=(parse_task_id,),
            outputs=(paths["source"],),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="workflow",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=workflow_owned_paths,
            readable_paths=("src/codemesh/shared/",),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"wire command workflow after parser for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=bundle_task_id,
            title=f"ship {module_name} cli product docs and examples",
            goal=f"ship {module_name} CLI product docs and examples for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.IMPLEMENT,
            selection=selection,
            scope_description=(
                f"Ship the user-facing CLI bundle for module {module_name}, including "
                "root README, USAGE guide, and example artifacts aligned to the approved "
                "command flow."
            ),
            depends_on=(workflow_task_id,),
            inputs=(workflow_task_id,),
            outputs=(
                product_paths["project_readme"],
                product_paths["usage"],
                product_paths["examples"],
            ),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="product_bundle",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=bundle_owned_paths,
            readable_paths=(paths["source"], "src/codemesh/shared/"),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"ship CLI bundle artifacts after workflow wiring for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=verify_task_id,
            title=f"verify {module_name} cli shipped bundle",
            goal=f"verify {module_name} CLI shipped bundle for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.VERIFY,
            selection=selection,
            scope_description=(
                f"Verify command UX, error handling, packaging metadata, root docs, "
                f"and shipped example expectations for module {module_name}."
            ),
            depends_on=(workflow_task_id, bundle_task_id),
            inputs=(workflow_task_id, bundle_task_id),
            outputs=(paths["tests"],),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="verify",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=verify_owned_paths,
            readable_paths=(
                paths["source"],
                "src/codemesh/shared/",
                product_paths["package_init"],
                product_paths["pyproject"],
                product_paths["project_readme"],
                product_paths["usage"],
                product_paths["examples"],
            ),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"verify CLI workflow for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
        _contract(
            mission_id=mission_id,
            task_id=document_task_id,
            title=f"document {module_name} cli delivery evidence",
            goal=f"document {module_name} CLI delivery evidence for mission {mission_id}",
            module_name=module_name,
            phase=TaskPhase.DOCUMENT,
            selection=selection,
            scope_description=(
                f"Record the verified CLI delivery evidence for module {module_name} in "
                "module-local README and PROCESS without reopening shipped product scope."
            ),
            depends_on=(verify_task_id,),
            inputs=(verify_task_id,),
            outputs=(paths["process"], paths["readme"]),
            tests=(paths["tests"],),
            docs=docs,
            acceptance=_cli_tool_leaf_acceptance(
                module_name=module_name,
                leaf="document",
                mission_acceptance=acceptance_criteria,
            ),
            owned_paths=document_owned_paths,
            readable_paths=(
                paths["source"],
                paths["tests"],
                product_paths["project_readme"],
                product_paths["usage"],
                product_paths["examples"],
                "src/codemesh/shared/",
            ),
            forbidden_paths=forbidden_paths,
            decision_rationale=f"document verified CLI delivery evidence for {module_name}",
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document_ref=architecture_document_ref,
            termination_contract_ref=_termination_contract_ref(
                mission_id=mission_id,
                architecture_document=architecture_document,
                architecture_document_ref=architecture_document_ref,
            ),
            product_execution_mapping_ref=product_execution_mapping_ref,
            product_scope_refs=_product_scope_refs(module_name, architecture_document),
        ),
    )
    return nodes, contracts, task_sequence + 6


def _branch_smoke_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        f"\"import importlib; importlib.import_module('codemesh.{module_name}')\""
    )


def _module_artifact_probe_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_module_artifact_branch_acceptance_probe; "
        f"run_module_artifact_branch_acceptance_probe('{module_name}')\""
    )


def _module_probe_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_module_branch_acceptance_probe; "
        f"run_module_branch_acceptance_probe('{module_name}')\""
    )


def _cli_tool_product_probe_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_cli_tool_product_branch_acceptance_probe; "
        f"run_cli_tool_product_branch_acceptance_probe('{module_name}')\""
    )


def _contract_freeze_probe_command(module_name: str) -> str:
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_contract_freeze_branch_acceptance_probe; "
        f"run_contract_freeze_branch_acceptance_probe('{module_name}')\""
    )


def _cross_entry_probe_command() -> str:
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_cross_entry_integration_probe; "
        "run_cross_entry_integration_probe()\""
    )


def _module_paths(module_name: str) -> dict[str, str]:
    return {
        "process": f"src/codemesh/{module_name}/PROCESS.md",
        "readme": f"src/codemesh/{module_name}/README.md",
        "source": f"src/codemesh/{module_name}/",
        "tests": f"tests/{module_name}/",
    }


def _cli_tool_product_paths() -> dict[str, str]:
    return {
        "package_init": "src/codemesh/__init__.py",
        "pyproject": "pyproject.toml",
        "project_readme": "README.md",
        "usage": "USAGE.md",
        "examples": "examples/",
    }


def _cli_tool_owned_paths(module_name: str) -> tuple[str, ...]:
    paths = _module_paths(module_name)
    product_paths = _cli_tool_product_paths()
    return tuple(
        dict.fromkeys(
            (
                paths["source"],
                paths["tests"],
                paths["process"],
                paths["readme"],
                product_paths["package_init"],
                product_paths["pyproject"],
                product_paths["project_readme"],
                product_paths["usage"],
                product_paths["examples"],
            )
        )
    )


def _contract_freeze_integration_probe_command(module_names: tuple[str, ...]) -> str:
    module_args = ", ".join(repr(module_name) for module_name in module_names)
    return (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_contract_freeze_integration_probe; "
        f"run_contract_freeze_integration_probe({module_args})\""
    )


def build_cross_entry_integration_branch(
    *,
    mission_id: str,
    branch_sequence: int,
    verify_task_ids: tuple[str, ...],
    architecture_document: ArchitectureDocument | None,
    module_names: tuple[str, ...],
) -> TaskNode | None:
    termination_contract = (
        architecture_document.termination_contract if architecture_document is not None else None
    )
    if termination_contract is None or not verify_task_ids:
        return None
    scope: list[str] = []
    for module_name in module_names:
        paths = _module_paths(module_name)
        scope.extend((paths["source"], paths["tests"]))
    return TaskNode(
        task_id=f"{mission_id}-B{branch_sequence}",
        name="cross-entry termination consistency branch",
        node_type=TaskNodeType.BRANCH,
        children=verify_task_ids,
        branch_acceptance=BranchAcceptance(
            scope=tuple(dict.fromkeys(scope)),
            acceptance_checks=(
                _cross_entry_probe_command(),
            ),
        ),
    )


def build_contract_freeze_integration_branch(
    *,
    mission_id: str,
    branch_sequence: int,
    verify_task_ids: tuple[str, ...],
    module_names: tuple[str, ...],
    selection: PlanTemplateSelection,
) -> TaskNode | None:
    if selection.plan_template is not PlanTemplate.CONTRACT_FREEZE:
        return None
    if len(module_names) < 2 or not verify_task_ids:
        return None
    scope: list[str] = []
    for module_name in module_names:
        paths = _module_paths(module_name)
        scope.extend((paths["source"], paths["tests"]))
    return TaskNode(
        task_id=f"{mission_id}-B{branch_sequence}",
        name="cross-module contract alignment branch",
        node_type=TaskNodeType.BRANCH,
        children=verify_task_ids,
        branch_acceptance=BranchAcceptance(
            scope=tuple(dict.fromkeys(scope)),
            acceptance_checks=(
                _contract_freeze_integration_probe_command(module_names),
            ),
        ),
    )


def _branch_node(
    *,
    branch_id: str,
    module_name: str,
    name_suffix: str,
    child_task_ids: tuple[str, ...],
    scope: tuple[str, ...],
    acceptance_checks: tuple[str, ...],
) -> TaskNode:
    return TaskNode(
        task_id=branch_id,
        name=f"{module_name} {name_suffix}",
        node_type=TaskNodeType.BRANCH,
        children=child_task_ids,
        branch_acceptance=BranchAcceptance(
            scope=scope,
            acceptance_checks=acceptance_checks,
        ),
    )


def _contract(
    *,
    mission_id: str,
    task_id: str,
    title: str,
    goal: str,
    module_name: str,
    phase: TaskPhase,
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
    termination_contract_ref: str | None = None,
    product_execution_mapping_ref: str | None = None,
    product_scope_refs: tuple[str, ...] = (),
    depends_on: tuple[str, ...] = (),
    inputs: tuple[str, ...] = (),
) -> TaskContract:
    process_doc_path = docs[0]
    return TaskContract(
        task_id=task_id,
        title=title,
        goal=goal,
        module=module_name,
        phase=phase,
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
            termination_contract_ref=termination_contract_ref,
            product_execution_mapping_ref=product_execution_mapping_ref,
            architecture_module=module_name,
            product_scope_refs=product_scope_refs,
            acceptance_criteria_refs=acceptance,
            decision_rationale=decision_rationale,
        ),
        rollback_plan=_rollback_plan(
            phase=phase,
            module_name=module_name,
            owned_paths=owned_paths,
            docs=docs,
            depends_on=depends_on,
        ),
        execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
    )


def _branch_acceptance_checks(
    module_name: str,
    architecture_document: ArchitectureDocument | None,
    selection: PlanTemplateSelection,
) -> tuple[str, ...]:
    checks = [_branch_smoke_command(module_name)]
    if selection.plan_template is PlanTemplate.CLI_TOOL:
        checks.append(_cli_tool_product_probe_command(module_name))
    else:
        checks.append(_module_artifact_probe_command(module_name))
    if selection.plan_template is PlanTemplate.CONTRACT_FREEZE:
        checks.append(_contract_freeze_probe_command(module_name))
    termination_contract = (
        architecture_document.termination_contract if architecture_document is not None else None
    )
    if termination_contract is not None:
        checks.append(_module_probe_command(module_name))
    return tuple(checks)


def _rollback_plan(
    *,
    phase: TaskPhase,
    module_name: str,
    owned_paths: tuple[str, ...],
    docs: tuple[str, ...],
    depends_on: tuple[str, ...],
) -> RollbackPlan:
    if phase is TaskPhase.DOCUMENT:
        return RollbackPlan(
            restore_paths=owned_paths,
            follow_up_task_id=depends_on[0] if depends_on else None,
            notes=(
                (
                    f"Discard {module_name} delivery-note edits if they no "
                    "longer reflect verified evidence."
                ),
                "Do not reopen source changes from the documentation leaf; send work back instead.",
            ),
        )
    if phase is TaskPhase.VERIFY:
        return RollbackPlan(
            restore_paths=owned_paths,
            follow_up_task_id=depends_on[0] if depends_on else None,
            notes=(
                f"Keep {module_name} verification isolated to tests and acceptance evidence.",
                (
                    "If verification discovers source defects, send back to "
                    "the previous leaf instead of widening scope."
                ),
            ),
        )
    if phase is TaskPhase.CONTRACT:
        return RollbackPlan(
            restore_paths=tuple(dict.fromkeys((*owned_paths, *docs))),
            notes=(
                (
                    f"Rollback the {module_name} contract anchor and rerun "
                    "convergence before implementation continues."
                ),
            ),
        )
    return RollbackPlan(
        restore_paths=tuple(dict.fromkeys((*owned_paths, *docs))),
        notes=(
            (
                f"Restore {module_name} implementation changes from a clean "
                "workspace snapshot if QA rejects this leaf."
            ),
        ),
    )


def _leaf_acceptance(
    *,
    module_name: str,
    verify_phase: bool,
    mission_acceptance: tuple[str, ...],
    architecture_document: ArchitectureDocument | None,
) -> tuple[str, ...]:
    termination_contract = (
        architecture_document.termination_contract if architecture_document is not None else None
    )
    if termination_contract is not None:
        return _termination_leaf_acceptance(
            module_name=module_name,
            verify_phase=verify_phase,
            termination_contract=termination_contract,
        )
    mission_focus = mission_acceptance
    if verify_phase:
        return (
            *tuple(
                f"{module_name} verification preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            f"{module_name} tests verify the approved slice inside owned paths only",
            f"{module_name} PROCESS.md and README.md record the delivered evidence",
            f"{module_name} verification does not widen scope beyond the approved slice",
        )
    return (
        *tuple(
            f"{module_name} implementation preserves mission focus: {criterion}"
            for criterion in mission_focus
        ),
        f"{module_name} implementation stays inside owned paths and declared module scope",
        f"{module_name} changes preserve the approved product slice without inventing new surfaces",
        f"{module_name} delivery remains traceable to the approved artifacts and contract set",
    )


def _documentation_leaf_acceptance(
    *,
    module_name: str,
    mission_acceptance: tuple[str, ...],
    architecture_document: ArchitectureDocument | None,
) -> tuple[str, ...]:
    termination_contract = (
        architecture_document.termination_contract if architecture_document is not None else None
    )
    mission_focus = mission_acceptance
    documentation_rules = [
        *tuple(
            f"{module_name} delivery notes preserve mission focus: {criterion}"
            for criterion in mission_focus
        ),
        f"{module_name} README.md and PROCESS.md summarize only verified evidence from owned scope",
        f"{module_name} delivery notes make rollback expectations explicit for upward review",
        f"{module_name} documentation does not invent new product scope or hidden dependencies",
    ]
    if termination_contract is not None:
        documentation_rules.insert(
            1,
            (
                f"{module_name} delivery notes restate the canonical termination contract "
                "without local renaming or semantic drift"
            ),
        )
    return tuple(documentation_rules)


def _termination_leaf_acceptance(
    *,
    module_name: str,
    verify_phase: bool,
    termination_contract: TerminationContract,
) -> tuple[str, ...]:
    canonical_fields = ", ".join(termination_contract.canonical_fields)
    if module_name == "missions":
        if verify_phase:
            return (
                "missions verification proves completed and review_completed stay "
                "inside the same canonical termination contract",
                "missions verification preserves canonical fields: " + canonical_fields,
                "missions verification confirms polling is not the primary "
                "termination source",
            )
        return (
            "missions implementation emits the canonical termination signal "
            "before downstream surfaces read completion",
            "missions keeps completed and review_completed inside one shared "
            "termination contract",
            "missions preserves canonical fields: " + canonical_fields,
        )
    if module_name == "api":
        if verify_phase:
            return (
                "api verification proves direct termination observations use "
                "the canonical termination contract",
                "api verification keeps completed and review_completed under "
                "the same contract without local renaming",
                "api verification confirms polling is not the primary completion path",
            )
        return (
            "api implementation exposes the canonical termination fact "
            "directly through mission read surfaces",
            "api does not invent a separate completion model outside the "
            "unified termination contract",
            "api preserves canonical fields: " + canonical_fields,
        )
    if module_name == "shell":
        if verify_phase:
            return (
                "shell verification proves operators see the canonical termination fact directly",
                "shell verification keeps completed and review_completed under "
                "the same contract language as api and missions",
                "shell verification confirms local polling does not replace "
                "the canonical termination source",
            )
        return (
            "shell implementation renders the canonical termination fact "
            "directly to operators",
            "shell does not fork shell-local completion semantics outside the "
            "shared contract",
            "shell preserves canonical fields: " + canonical_fields,
        )
    if module_name == "observability":
        if verify_phase:
            return (
                "observability verification proves the canonical termination "
                "fact is recorded with source_ref and evidence_ref",
                "observability verification keeps completed and "
                "review_completed under the same contract",
                "observability verification confirms polling remains fallback "
                "rather than the primary source",
            )
        return (
            "observability implementation records the canonical termination "
            "fact with source_ref and evidence_ref",
            "observability does not invent a separate audit status model "
            "outside the shared termination contract",
            "observability preserves canonical fields: " + canonical_fields,
        )
    return _leaf_acceptance(
        module_name=module_name,
        verify_phase=verify_phase,
        mission_acceptance=(),
        architecture_document=None,
    )


def _contract_freeze_leaf_acceptance(
    *,
    module_name: str,
    verify_phase: bool,
    mission_acceptance: tuple[str, ...],
) -> tuple[str, ...]:
    mission_focus = mission_acceptance
    if verify_phase:
        return (
            *tuple(
                f"{module_name} contract verification preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} verification pins one canonical contract statement "
                "and one boundary rule"
            ),
            (
                f"{module_name} verification confirms code, docs, and tests restate "
                "the same contract"
            ),
            f"{module_name} verification does not widen scope beyond the approved slice",
        )
    return (
        *tuple(
            f"{module_name} contract freeze preserves mission focus: {criterion}"
            for criterion in mission_focus
        ),
        f"{module_name} freezes one canonical contract anchor before local propagation begins",
        (
            f"{module_name} propagates the same contract across code, docs, and tests "
            "without scope drift"
        ),
        f"{module_name} keeps reviewer-facing boundary evidence inside owned paths only",
    )


def _cli_tool_leaf_acceptance(
    *,
    module_name: str,
    leaf: str,
    mission_acceptance: tuple[str, ...],
) -> tuple[str, ...]:
    mission_focus = mission_acceptance
    if leaf == "bootstrap":
        return (
            *tuple(
                f"{module_name} CLI bootstrap preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} bootstrap owns the runnable package root, package export, "
                "and packaging metadata for one empty-folder CLI product"
            ),
            (
                f"{module_name} bootstrap does not pre-allocate extra commands or services "
                "outside the approved product bundle"
            ),
            (
                f"{module_name} bootstrap keeps the command surface reducible to one "
                "explicit entrypoint"
            ),
        )
    if leaf == "argument_surface":
        return (
            *tuple(
                f"{module_name} CLI argument surface preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} argument parsing keeps one explicit console command and "
                "one bounded set of arguments"
            ),
            (
                f"{module_name} entrypoint wiring stays inside the module package without "
                "creating hidden root-level behavior"
            ),
            (
                f"{module_name} argument surface does not widen into extra commands "
                "or background services"
            ),
        )
    if leaf == "workflow":
        return (
            *tuple(
                f"{module_name} CLI workflow preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} workflow keeps command behavior, output path handling, "
                "and failure feedback inside one product bundle"
            ),
            (
                f"{module_name} workflow stays aligned with the approved command contract "
                "instead of inventing a second execution path"
            ),
            (
                f"{module_name} workflow remains traceable to the approved artifacts "
                "and module boundary"
            ),
        )
    if leaf == "product_bundle":
        return (
            *tuple(
                f"{module_name} shipped CLI bundle preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} root README.md, USAGE.md, and examples/ describe the same "
                "command behavior that the module implements"
            ),
            (
                f"{module_name} shipped bundle keeps sample input and output expectation "
                "artifacts inside the approved product scope"
            ),
            (
                f"{module_name} shipped bundle does not widen into extra commands, "
                "surfaces, or mock-only flows"
            ),
        )
    if leaf == "verify":
        return (
            *tuple(
                f"{module_name} CLI verification preserves mission focus: {criterion}"
                for criterion in mission_focus
            ),
            (
                f"{module_name} verification proves README.md, USAGE.md, sample input, and output "
                "expectations match the tested command behavior"
            ),
            (
                f"{module_name} verification keeps package metadata and root bundle artifacts "
                "consistent with the verified command surface"
            ),
            f"{module_name} verification does not reopen scope beyond the shipped CLI bundle",
        )
    return (
        *tuple(
            f"{module_name} CLI delivery documentation preserves mission focus: {criterion}"
            for criterion in mission_focus
        ),
        (
            f"{module_name} module-local README.md and PROCESS.md summarize only verified "
            "CLI behavior and shipped product evidence"
        ),
        (
            f"{module_name} delivery notes point back to the verified command contract, "
            "bundle artifacts, and rollback expectations"
        ),
        f"{module_name} delivery documentation does not reopen scope beyond the shipped CLI bundle",
    )


def _termination_contract_ref(
    *,
    mission_id: str,
    architecture_document: ArchitectureDocument | None,
    architecture_document_ref: str | None,
) -> str | None:
    termination_contract = (
        architecture_document.termination_contract if architecture_document is not None else None
    )
    if termination_contract is None:
        return None
    base_ref = architecture_document_ref or f"architecture_document:{mission_id}"
    return f"{base_ref}#{termination_contract.contract_name}"


def _sample_termination_contract() -> TerminationContract:
    return TerminationContract(
        summary=(
            "One canonical termination contract governs api, missions, shell, and "
            "observability."
        ),
        kind_relationship=(
            "completed and review_completed are two terminal kinds under the same "
            "unified termination contract."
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
                description="implementation completion",
            ),
            TerminationSignal(
                name="review:completed",
                kind=TerminationKind.REVIEW_COMPLETED,
                status="completed",
                source_ref="governance.upward_review_chain",
                evidence_ref="upward_review_chain",
                description="review completion",
            ),
        ),
        observations=(
            TerminationObservation(
                surface="missions",
                direct_fact="missions emits canonical termination",
                supported_kinds=(
                    TerminationKind.COMPLETED,
                    TerminationKind.REVIEW_COMPLETED,
                ),
                source_ref="missions.timeline",
                evidence_ref="execution_reports, upward_review_chain",
            ),
            TerminationObservation(
                surface="api",
                direct_fact="api exposes canonical termination",
                supported_kinds=(
                    TerminationKind.COMPLETED,
                    TerminationKind.REVIEW_COMPLETED,
                ),
                source_ref="api.mission_payloads",
                evidence_ref="mission_snapshot, gate packets",
            ),
            TerminationObservation(
                surface="shell",
                direct_fact="shell renders canonical termination",
                supported_kinds=(
                    TerminationKind.COMPLETED,
                    TerminationKind.REVIEW_COMPLETED,
                ),
                source_ref="shell.mission_inspector",
                evidence_ref="interactive mission read surface",
            ),
            TerminationObservation(
                surface="observability",
                direct_fact="observability records canonical termination",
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


def run_module_branch_acceptance_probe(module_name: str) -> None:
    contract = _sample_termination_contract()
    observation = next(
        (item for item in contract.observations if item.surface == module_name),
        None,
    )
    if observation is None:
        raise AssertionError(
            f"no canonical termination observation for module {module_name}"
        )
    implement_acceptance = _termination_leaf_acceptance(
        module_name=module_name,
        verify_phase=False,
        termination_contract=contract,
    )
    verify_acceptance = _termination_leaf_acceptance(
        module_name=module_name,
        verify_phase=True,
        termination_contract=contract,
    )
    if not any(
        "canonical termination" in item
        for item in (*implement_acceptance, *verify_acceptance)
    ):
        raise AssertionError(f"module {module_name} does not reference canonical termination")
    if "polling" not in " ".join(verify_acceptance):
        raise AssertionError(f"module {module_name} verify acceptance does not demote polling")
    if set(observation.supported_kinds) != set(contract.terminal_kinds):
        raise AssertionError(
            f"module {module_name} does not support the full terminal kind set"
        )


def run_module_artifact_branch_acceptance_probe(module_name: str) -> None:
    module_root = Path("src/codemesh") / module_name
    tests_root = Path("tests") / module_name
    required_paths = (
        module_root,
        module_root / "__init__.py",
        module_root / "README.md",
        module_root / "PROCESS.md",
        tests_root,
    )
    missing_paths = [str(path) for path in required_paths if not path.exists()]
    if missing_paths:
        raise AssertionError(
            "module branch acceptance is missing required artifacts: "
            + ", ".join(missing_paths)
        )
    readme_text = (module_root / "README.md").read_text(encoding="utf-8").strip()
    process_text = (module_root / "PROCESS.md").read_text(encoding="utf-8").strip()
    if not readme_text or not process_text:
        raise AssertionError(f"module {module_name} docs are empty")
    if not any(path.is_file() for path in tests_root.rglob("test_*.py")):
        raise AssertionError(f"module {module_name} has no branch-level test evidence")


def run_cli_tool_product_branch_acceptance_probe(module_name: str) -> None:
    run_module_artifact_branch_acceptance_probe(module_name)
    product_paths = _cli_tool_product_paths()
    required_paths = (
        Path(product_paths["package_init"]),
        Path(product_paths["pyproject"]),
        Path(product_paths["project_readme"]),
        Path(product_paths["usage"]),
        Path(product_paths["examples"]),
    )
    missing_paths = [str(path) for path in required_paths if not path.exists()]
    if missing_paths:
        raise AssertionError(
            "cli tool branch acceptance is missing required product artifacts: "
            + ", ".join(missing_paths)
        )

    text_paths = (
        Path(product_paths["package_init"]),
        Path(product_paths["project_readme"]),
        Path(product_paths["usage"]),
    )
    empty_paths = [str(path) for path in text_paths if not path.read_text(encoding="utf-8").strip()]
    if empty_paths:
        raise AssertionError(
            "cli tool branch acceptance found empty product docs: "
            + ", ".join(empty_paths)
        )

    examples_root = Path(product_paths["examples"])
    example_files = tuple(path for path in examples_root.rglob("*") if path.is_file())
    if len(example_files) < 2:
        raise AssertionError(
            "cli tool branch acceptance requires at least two example artifacts "
            "(sample input and output expectation)"
        )

    pyproject_text = Path(product_paths["pyproject"]).read_text(encoding="utf-8")
    expected_console_script = f'{module_name} = "codemesh.{module_name}.cli:main"'
    if expected_console_script not in pyproject_text:
        raise AssertionError(
            "cli tool branch acceptance could not find the expected console script entry: "
            + expected_console_script
        )


def run_contract_freeze_branch_acceptance_probe(module_name: str) -> None:
    run_module_artifact_branch_acceptance_probe(module_name)
    module_root = Path("src/codemesh") / module_name
    combined = (
        (module_root / "README.md").read_text(encoding="utf-8")
        + "\n"
        + (module_root / "PROCESS.md").read_text(encoding="utf-8")
    ).lower()
    contract_markers = (
        "contract",
        "boundary",
        "definition",
        "semantic",
        "semantics",
        "契约",
        "边界",
        "定义",
        "语义",
    )
    if not any(marker in combined for marker in contract_markers):
        raise AssertionError(
            f"module {module_name} docs do not expose contract-freeze language"
        )


def run_cross_entry_integration_probe() -> None:
    contract = _sample_termination_contract()
    if set(contract.terminal_kinds) != {
        TerminationKind.COMPLETED,
        TerminationKind.REVIEW_COMPLETED,
    }:
        raise AssertionError("terminal kinds are incomplete")
    observed_surfaces = {item.surface for item in contract.observations}
    expected_surfaces = {"api", "missions", "shell", "observability"}
    if observed_surfaces != expected_surfaces:
        raise AssertionError("cross-entry termination observations are incomplete")
    if "diagnostic fallback" not in contract.polling_policy:
        raise AssertionError("polling policy was not demoted from the primary path")


def run_contract_freeze_integration_probe(*module_names: str) -> None:
    if len(module_names) < 2:
        raise AssertionError("contract-freeze integration requires at least two modules")
    for module_name in module_names:
        run_contract_freeze_branch_acceptance_probe(module_name)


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


def _product_scope_refs(
    module_name: str,
    architecture_document: ArchitectureDocument | None,
) -> tuple[str, ...]:
    if architecture_document is None:
        return ()
    for module in architecture_document.module_responsibilities:
        if module.module == module_name:
            return module.product_scope_refs
    return ()
