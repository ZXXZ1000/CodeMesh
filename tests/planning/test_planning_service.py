from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from codemesh.decision import MissionBrief, OptionMemo, ProductDocument
from codemesh.planning import (
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    MergeStrategy,
    PlanningError,
    PlanningService,
    PlanTemplate,
    PlanTemplateSelection,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskPhase,
    Traceability,
)
from codemesh.planning.templates import run_cli_tool_product_branch_acceptance_probe


class StubTemplateSelector:
    def select(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
    ) -> PlanTemplateSelection:
        return PlanTemplateSelection(
            plan_template=PlanTemplate.CLI_TOOL,
            template_reason="stub selector forced cli path",
        )


class BackendCrudSelector:
    def select(
        self,
        *,
        goal: str,
        modules: tuple[str, ...],
        acceptance_criteria: tuple[str, ...],
    ) -> PlanTemplateSelection:
        del goal, modules, acceptance_criteria
        return PlanTemplateSelection(
            plan_template=PlanTemplate.BACKEND_CRUD,
            template_reason="stub selector forced backend path",
        )


def build_contract(task_id: str = "T-1") -> TaskContract:
    return TaskContract(
        task_id=task_id,
        title="bootstrap skeleton",
        goal="create package skeleton",
        module="app",
        scope_description=(
            "Create the app package skeleton and avoid modifying execution "
            "or qa modules."
        ),
        tests=("tests/app/test_bootstrap.py",),
        docs=("src/codemesh/app/PROCESS.md", "src/codemesh/app/README.md"),
        acceptance=("tests pass",),
        filesystem_scope=FilesystemScope(
            owned_paths=("src/codemesh/app/",),
            readable_paths=("src/codemesh/shared/",),
        ),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref="option_memo_v1.md",
            architecture_module="app",
            acceptance_criteria_refs=("criterion_1",),
            decision_rationale="bootstrap first",
        ),
        execution_protocol=ExecutionProtocol(process_doc_path="src/codemesh/app/PROCESS.md"),
    )


def test_build_task_tree_returns_valid_tree() -> None:
    service = PlanningService()
    tree = service.build_task_tree(
        [
            TaskNode(task_id="T-1", name="bootstrap", node_type=TaskNodeType.LEAF),
            TaskNode(
                task_id="T-2",
                name="mission models",
                node_type=TaskNodeType.LEAF,
                depends_on=("T-1",),
            ),
            TaskNode(
                task_id="B-1",
                name="foundation branch",
                node_type=TaskNodeType.BRANCH,
                children=("T-1", "T-2"),
                branch_acceptance=BranchAcceptance(
                    acceptance_checks=("PYTHONPATH=src python3 -m pytest tests -q",),
                ),
            ),
        ]
    )

    assert len(tree.nodes) == 3
    execution_order = service.execution_order(tree)
    assert execution_order in (("T-1", "B-1", "T-2"), ("T-1", "T-2", "B-1"))


def test_build_task_tree_rejects_missing_dependency() -> None:
    service = PlanningService()

    with pytest.raises(PlanningError):
        service.build_task_tree(
            [
                TaskNode(
                    task_id="T-2",
                    name="mission models",
                    node_type=TaskNodeType.LEAF,
                    depends_on=("missing",),
                )
            ]
        )


def test_branch_node_requires_children() -> None:
    with pytest.raises(ValidationError):
        TaskNode(task_id="B-1", name="broken branch", node_type=TaskNodeType.BRANCH)


def test_contract_requires_process_doc_in_docs() -> None:
    with pytest.raises(ValidationError):
        TaskContract(
            task_id="T-1",
            title="broken contract",
            goal="forget process doc",
            module="app",
            scope_description="Intentionally broken contract for validation coverage.",
            tests=("tests/app/test_bootstrap.py",),
            docs=("src/codemesh/app/README.md",),
            acceptance=("tests pass",),
            filesystem_scope=FilesystemScope(owned_paths=("src/codemesh/app/",)),
            import_policy=ImportPolicy(),
            traceability=Traceability(
                option_memo_ref="option_memo_v1.md",
                architecture_module="app",
                decision_rationale="bootstrap first",
            ),
            execution_protocol=ExecutionProtocol(process_doc_path="src/codemesh/app/PROCESS.md"),
        )


def test_build_contract_keeps_strong_typing() -> None:
    service = PlanningService()
    contract = service.build_contract(build_contract())

    assert contract.filesystem_scope.owned_paths == ("src/codemesh/app/",)
    assert contract.context_contract.approved_artifact_refs == ("option_memo_v1.md",)
    assert contract.context_contract.dependency_task_ids == ()
    assert contract.execution_protocol.process_doc_path == "src/codemesh/app/PROCESS.md"
    assert contract.merge_policy.strategy == MergeStrategy.TASK_BRANCH
    assert contract.plan_template is None
    assert contract.scope_description.startswith("Create the app package skeleton")


def test_contract_rejects_undeclared_inputs() -> None:
    with pytest.raises(ValidationError):
        TaskContract.model_validate(
            {
                **build_contract().model_dump(mode="json"),
                "depends_on": ("T-0",),
                "inputs": ("ghost-context",),
            }
        )


def test_select_template_picks_backend_crud_for_backend_requirements() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="build backend CRUD endpoints with repository persistence",
        modules=("orders",),
        acceptance_criteria=("create/read/update/delete works",),
    )

    assert selection.plan_template == PlanTemplate.BACKEND_CRUD
    assert "backend CRUD delivery pattern" in selection.template_reason


def test_select_template_picks_cli_tool_for_cli_preferences() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="bootstrap task runner",
        modules=("shell",),
        acceptance_criteria=("cli help output works",),
    )

    assert selection.plan_template == PlanTemplate.CLI_TOOL
    assert "CLI-focused delivery pattern" in selection.template_reason


def test_select_template_does_not_treat_shell_surface_as_cli_scaffold() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="unify completion signals across api missions shell observability",
        modules=("api", "missions", "shell", "observability"),
        acceptance_criteria=("same termination signal is visible across all four surfaces",),
    )

    assert selection.plan_template == PlanTemplate.LIBRARY_PACKAGE
    assert "conservative module-package delivery pattern" in selection.template_reason


def test_select_template_picks_contract_freeze_for_semantic_boundary_requirements() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="make repository QA baseline debt semantics explicit",
        modules=("qa",),
        acceptance_criteria=("repository QA keeps baseline debt outside touched scope explicit",),
    )

    assert selection.plan_template == PlanTemplate.CONTRACT_FREEZE
    assert "contract-freeze delivery pattern" in selection.template_reason


def test_build_foundation_plan_defaults_to_library_package_for_compatibility() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
        architecture_document_ref="architecture_document:mission-123",
    )

    assert len(tree.nodes) == 4
    assert len(contracts) == 3
    assert contracts[0].task_id == "mission-123-T1"
    assert contracts[0].plan_template == PlanTemplate.LIBRARY_PACKAGE
    assert contracts[0].title == "implement app approved slice"
    assert contracts[0].phase == TaskPhase.IMPLEMENT
    assert contracts[0].rollback_plan.restore_paths == (
        "src/codemesh/app/",
        "src/codemesh/app/PROCESS.md",
        "src/codemesh/app/README.md",
    )
    assert contracts[1].title == "verify app contract evidence"
    assert contracts[1].depends_on == ("mission-123-T1",)
    assert contracts[1].inputs == ("mission-123-T1",)
    assert contracts[1].phase == TaskPhase.VERIFY
    assert contracts[2].title == "document app delivery evidence"
    assert contracts[2].depends_on == ("mission-123-T2",)
    assert contracts[2].inputs == ("mission-123-T2",)
    assert contracts[2].phase == TaskPhase.DOCUMENT
    assert contracts[1].template_reason is not None
    assert contracts[0].traceability.mission_brief_ref == "mission_brief:mission-123"
    assert contracts[1].traceability.mission_brief_ref == "mission_brief:mission-123"
    assert contracts[2].traceability.mission_brief_ref == "mission_brief:mission-123"
    assert contracts[0].traceability.option_memo_ref == "option_memo:mission-123"
    assert contracts[1].context_contract.dependency_task_ids == ("mission-123-T1",)
    assert contracts[2].context_contract.dependency_task_ids == ("mission-123-T2",)
    assert (
        contracts[0].traceability.architecture_document_ref
        == "architecture_document:mission-123"
    )
    assert (
        contracts[1].traceability.architecture_document_ref
        == "architecture_document:mission-123"
    )
    assert (
        contracts[2].traceability.architecture_document_ref
        == "architecture_document:mission-123"
    )


def test_build_foundation_plan_uses_contract_freeze_for_semantic_boundary_contracts() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-focus",
        module="qa",
        goal=(
            "Make repository QA baseline debt semantics explicit for the qa module "
            "and keep the implementation/doc/test loop inside the qa boundary."
        ),
        acceptance_criteria=("repository QA keeps baseline debt outside touched scope explicit",),
        architecture_document_ref="architecture_document:mission-focus",
    )

    assert len(tree.nodes) == 4
    assert [contract.plan_template for contract in contracts] == [
        PlanTemplate.CONTRACT_FREEZE,
        PlanTemplate.CONTRACT_FREEZE,
        PlanTemplate.CONTRACT_FREEZE,
    ]
    assert [contract.title for contract in contracts] == [
        "freeze qa contract anchor",
        "propagate qa contract through local surfaces",
        "verify qa contract evidence",
    ]
    assert "canonical contract statement" in contracts[0].scope_description
    assert "local implementation, documentation, and tests" in contracts[1].scope_description
    assert any(
        "baseline debt outside touched scope explicit" in criterion
        for criterion in contracts[0].acceptance
    )
    assert any(
        "canonical contract statement" in criterion
        for criterion in contracts[2].acceptance
    )
    branch_node = next(node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH)
    assert branch_node.name == "qa contract freeze branch"
    assert len(branch_node.branch_acceptance.acceptance_checks) == 3


def test_build_architecture_document_returns_approved_blueprint() -> None:
    service = PlanningService()
    brief = MissionBrief(
        goal="Build a user service",
        in_scope=("app module", "api module"),
        acceptance_criteria=("service boundary is approved",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    memo = OptionMemo(
        recommended_option="service_first_contract_slice",
        rationale="Prefer explicit service boundaries first.",
        modules=("app", "api"),
    )
    product_document = ProductDocument(
        title="Build a user service",
        goal="Build a user service",
        problem_statement="Converge the first approved slice.",
        target_outcome="Approve one bounded service slice before execution.",
        user_value="Keep the first delivery auditable and small.",
        acceptance_criteria=("service boundary is approved",),
        constraints=("no mock runtime mainline",),
        recommended_option="service_first_contract_slice",
        recommended_modules=("app", "api"),
        decision_rationale="Prefer explicit service boundaries first.",
    )

    architecture_document = service.build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=memo,
        modules=("app", "api"),
        product_document_ref="product_document:mission-123",
    )

    assert architecture_document.artifact_type == "architecture_document"
    assert architecture_document.goal == "Build a user service"
    assert architecture_document.product_document_ref == "product_document:mission-123"
    assert architecture_document.approved_product_modules == ("app", "api")
    assert architecture_document.recommended_modules == ("app", "api")
    assert architecture_document.termination_contract is None
    assert architecture_document.architecture_invariants
    assert all(
        "planning template anchor:" not in item
        for item in architecture_document.implementation_constraints
    )
    assert "Delivery pattern:" in architecture_document.decision_rationale
    assert architecture_document.module_responsibilities[0].module == "app"
    assert architecture_document.module_responsibilities[0].product_scope_refs == ("app",)
    assert architecture_document.interface_contracts[0].name == "product_to_architecture"
    assert architecture_document.task_decomposition_rules
    assert any(
        "contract-aware module delivery pattern" in rule
        for rule in architecture_document.task_decomposition_rules
    )


def test_build_architecture_document_explicitly_owns_cli_root_docs_and_examples() -> None:
    service = PlanningService(template_selector=StubTemplateSelector())
    brief = MissionBrief(
        goal="Ship a note brief CLI",
        in_scope=("notebrief module",),
        acceptance_criteria=("CLI bundle stays aligned",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    memo = OptionMemo(
        recommended_option="compatibility_cli_slice",
        rationale="Keep the CLI bundle small and explicit.",
        modules=("notebrief",),
    )
    product_document = ProductDocument(
        title="Ship a note brief CLI",
        goal="Ship a note brief CLI",
        problem_statement="Keep the CLI bundle explicit.",
        target_outcome="Freeze one CLI-facing module boundary before execution.",
        user_value="Make the CLI product bundle auditable.",
        acceptance_criteria=("CLI bundle stays aligned",),
        constraints=("no mock runtime mainline",),
        recommended_option="compatibility_cli_slice",
        recommended_modules=("notebrief",),
        decision_rationale="Keep the CLI bundle small and explicit.",
    )

    architecture_document = service.build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=memo,
        modules=("notebrief",),
        product_document_ref="product_document:mission-cli",
        plan_template=PlanTemplate.CLI_TOOL,
    )

    module = architecture_document.module_responsibilities[0]

    assert module.owned_paths == (
        "src/codemesh/notebrief/",
        "tests/notebrief/",
        "src/codemesh/notebrief/README.md",
        "src/codemesh/notebrief/PROCESS.md",
        "README.md",
        "USAGE.md",
        "examples/",
    )
    assert "repo-root product docs and shipped examples" in module.outputs
    assert "repo-root docs" in module.responsibility


def test_build_architecture_document_uses_contract_freeze_decomposition_for_semantic_goal() -> None:
    service = PlanningService()
    brief = MissionBrief(
        goal=(
            "Make repository QA baseline debt semantics explicit for the qa module "
            "and keep the implementation/doc/test loop inside the qa boundary."
        ),
        in_scope=("qa module",),
        acceptance_criteria=("repository QA keeps baseline debt outside touched scope explicit",),
        risk_boundaries=("scope drift must be rejected immediately",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    memo = OptionMemo(
        recommended_option="qa_baseline_debt_contract_freeze",
        rationale="Freeze one shared baseline debt meaning inside qa.",
        modules=("qa",),
    )
    product_document = ProductDocument(
        title="Freeze qa baseline debt contract",
        goal=brief.goal,
        problem_statement="This is a semantics and boundary task, not a repo-wide redesign.",
        target_outcome="One explicit baseline debt definition stays inside qa.",
        user_value="Contributors and reviewers share one contract and one boundary rule.",
        acceptance_criteria=brief.acceptance_criteria,
        constraints=("The only authorized boundary is qa.",),
        recommended_option="qa_baseline_debt_contract_freeze",
        recommended_modules=("qa",),
        decision_rationale="Freeze one shared baseline debt meaning inside qa.",
    )

    architecture_document = service.build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=memo,
        modules=("qa",),
        product_document_ref="product_document:mission-qa",
    )

    assert "contract-freeze delivery pattern" in architecture_document.decision_rationale
    assert any(
        "Use the contract-freeze pattern" in rule
        for rule in architecture_document.task_decomposition_rules
    )
    assert any(
        "cross-module contract alignment branch" in rule
        for rule in architecture_document.task_decomposition_rules
    )


def test_build_architecture_document_adds_canonical_termination_contract_for_surface_slice(
) -> None:
    service = PlanningService()
    brief = MissionBrief(
        goal="Unify completion and approval status across api missions shell observability",
        in_scope=("api", "missions", "shell", "observability"),
        acceptance_criteria=(
            "same termination signal is visible across all four surfaces",
        ),
        risk_boundaries=("polling is fallback only",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    memo = OptionMemo(
        recommended_option="unified_termination_contract",
        rationale="Keep one canonical termination contract across all four surfaces.",
        modules=("api", "missions", "shell", "observability"),
    )
    product_document = ProductDocument(
        title="Unify termination",
        goal="Unify completion and approval status across api missions shell observability",
        problem_statement="Replace polling inference with one direct termination fact.",
        target_outcome="Operators can see one canonical end state across all four surfaces.",
        user_value="Completion and review completion are directly perceptible.",
        acceptance_criteria=("same termination signal is visible across all four surfaces",),
        constraints=("polling is fallback only",),
        recommended_option="unified_termination_contract",
        recommended_modules=("api", "missions", "shell", "observability"),
        decision_rationale="Keep one canonical termination contract across all four surfaces.",
    )

    architecture_document = service.build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=memo,
        modules=("api", "missions", "shell", "observability"),
        product_document_ref="product_document:mission-termination",
    )

    assert architecture_document.termination_contract is not None
    assert (
        architecture_document.termination_contract.contract_name
        == "unified_termination_contract"
    )
    assert tuple(
        kind.value
        for kind in architecture_document.termination_contract.terminal_kinds
    ) == ("completed", "review_completed")
    assert {
        observation.surface
        for observation in architecture_document.termination_contract.observations
    } == {"api", "missions", "shell", "observability"}
    assert any(
        contract.name == "unified_termination_contract"
        for contract in architecture_document.interface_contracts
    )
    assert any(
        step.target == "unified termination contract"
        for step in architecture_document.data_flow
    )
    assert any(
        "cross-entry integration branch" in rule
        for rule in architecture_document.task_decomposition_rules
    )
    assert all(
        "planning template anchor:" not in item
        for item in architecture_document.implementation_constraints
    )


def test_build_product_execution_mapping_keeps_unmapped_execution_modules_explicit() -> None:
    service = PlanningService()
    brief = MissionBrief(
        goal="Build a user service",
        in_scope=("app module", "api module"),
        acceptance_criteria=("service boundary is approved",),
        coding_profile={"language": "python", "runtime": "3.11"},
    )
    memo = OptionMemo(
        recommended_option="service_first_contract_slice",
        rationale="Prefer explicit service boundaries first.",
        modules=("app", "api"),
    )
    product_document = ProductDocument(
        title="Build a user service",
        goal="Build a user service",
        problem_statement="Converge the first approved slice.",
        target_outcome="Approve one bounded service slice before execution.",
        user_value="Keep the first delivery auditable and small.",
        acceptance_criteria=("service boundary is approved",),
        constraints=("no mock runtime mainline",),
        recommended_option="service_first_contract_slice",
        recommended_modules=("app", "api"),
        decision_rationale="Prefer explicit service boundaries first.",
    )

    architecture_document = service.build_architecture_document(
        product_document=product_document,
        mission_brief=brief,
        option_memo=memo,
        modules=("api", "missions", "tui"),
        product_document_ref="product_document:mission-123",
    )
    mapping = service.build_product_execution_mapping(
        architecture_document=architecture_document,
        architecture_document_ref="architecture_document:mission-123",
    )

    assert mapping.artifact_type == "product_execution_mapping"
    assert mapping.approved_product_modules == ("app", "api")
    assert mapping.execution_modules == ("api", "missions", "tui")
    assert mapping.entries[0].execution_module == "api"
    assert mapping.entries[0].product_scope_refs == ("api",)
    assert mapping.entries[0].status.value == "direct"
    assert mapping.entries[1].execution_module == "missions"
    assert mapping.entries[1].product_scope_refs == ()
    assert mapping.entries[1].status.value == "unmapped"
    assert mapping.entries[2].execution_module == "tui"
    assert mapping.uncovered_product_modules == ("app",)
    assert mapping.architecture_document_ref == "architecture_document:mission-123"
    assert mapping.summary.startswith("traceability is partial")


def test_build_foundation_plan_supports_multiple_modules_with_library_template() -> None:
    service = PlanningService()
    architecture_document = service.build_architecture_document(
        product_document=ProductDocument(
            title="Build a user service",
            goal="Build a user service",
            problem_statement="Converge the first approved slice.",
            target_outcome="Approve one bounded service slice before execution.",
            user_value="Keep the first delivery auditable and small.",
            acceptance_criteria=("tests pass",),
            constraints=("no mock runtime mainline",),
            recommended_option="service_first_contract_slice",
            recommended_modules=("app", "api"),
            decision_rationale="Prefer explicit service boundaries first.",
        ),
        mission_brief=MissionBrief(
            goal="Build a user service",
            in_scope=("app module", "api module"),
            acceptance_criteria=("tests pass",),
            coding_profile={"language": "python", "runtime": "3.11"},
        ),
        option_memo=OptionMemo(
            recommended_option="service_first_contract_slice",
            rationale="Prefer explicit service boundaries first.",
            modules=("app", "api"),
        ),
        modules=("app", "api"),
        product_document_ref="product_document:mission-123",
    )

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        modules=("app", "api"),
        goal="bootstrap service modules",
        acceptance_criteria=("tests pass",),
        product_document_ref="product_document:mission-123",
        goal_brief_ref="goal_brief:mission-123",
        architecture_document=architecture_document,
        architecture_document_ref="architecture_document:mission-123",
        product_execution_mapping_ref="product_execution_mapping:mission-123",
    )

    assert len(tree.nodes) == 8
    assert len(contracts) == 6
    assert [contract.module for contract in contracts] == [
        "app",
        "app",
        "app",
        "api",
        "api",
        "api",
    ]
    assert [contract.plan_template for contract in contracts] == [
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
    ]
    assert [contract.phase for contract in contracts] == [
        TaskPhase.IMPLEMENT,
        TaskPhase.VERIFY,
        TaskPhase.DOCUMENT,
        TaskPhase.IMPLEMENT,
        TaskPhase.VERIFY,
        TaskPhase.DOCUMENT,
    ]
    assert contracts[3].task_id == "mission-123-T4"
    assert contracts[4].depends_on == ("mission-123-T4",)
    assert contracts[5].depends_on == ("mission-123-T5",)
    assert contracts[0].traceability.product_document_ref == "product_document:mission-123"
    assert contracts[0].traceability.goal_brief_ref == "goal_brief:mission-123"
    assert (
        contracts[0].traceability.product_execution_mapping_ref
        == "product_execution_mapping:mission-123"
    )
    assert contracts[0].traceability.product_scope_refs == ("app",)
    assert contracts[3].traceability.product_scope_refs == ("api",)
    assert contracts[0].context_contract.approved_artifact_refs == (
        "option_memo:mission-123",
        "mission_brief:mission-123",
        "product_document:mission-123",
        "goal_brief:mission-123",
        "architecture_document:mission-123",
        "product_execution_mapping:mission-123",
    )
    assert "src/codemesh/api/" in contracts[0].filesystem_scope.forbidden_paths
    assert "tests/api/" in contracts[0].filesystem_scope.forbidden_paths
    assert contracts[0].filesystem_scope.owned_paths == (
        "src/codemesh/app/",
    )
    assert contracts[1].filesystem_scope.owned_paths == (
        "tests/app/",
    )
    assert contracts[2].filesystem_scope.owned_paths == (
        "src/codemesh/app/PROCESS.md",
        "src/codemesh/app/README.md",
    )
    branch_nodes = [node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH]
    assert len(branch_nodes) == 2
    assert branch_nodes[1].children == ("mission-123-T4", "mission-123-T5", "mission-123-T6")
    assert branch_nodes[1].branch_acceptance is not None
    assert branch_nodes[1].branch_acceptance.scope == ("src/codemesh/api/", "tests/api/")


def test_build_foundation_plan_adds_cross_entry_integration_branch_for_termination_contract(
) -> None:
    service = PlanningService()
    architecture_document = service.build_architecture_document(
        product_document=ProductDocument(
            title="Unify termination",
            goal="Unify completion and approval status across api missions shell observability",
            problem_statement="Replace polling inference with one direct termination fact.",
            target_outcome="Operators can see one canonical end state across all four surfaces.",
            user_value="Completion and review completion are directly perceptible.",
            acceptance_criteria=("same termination signal is visible across all four surfaces",),
            constraints=("polling is fallback only",),
            recommended_option="unified_termination_contract",
            recommended_modules=("api", "missions", "shell", "observability"),
            decision_rationale="Keep one canonical termination contract across all four surfaces.",
        ),
        mission_brief=MissionBrief(
            goal="Unify completion and approval status across api missions shell observability",
            in_scope=("api", "missions", "shell", "observability"),
            acceptance_criteria=("same termination signal is visible across all four surfaces",),
            risk_boundaries=("polling is fallback only",),
            coding_profile={"language": "python", "runtime": "3.11"},
        ),
        option_memo=OptionMemo(
            recommended_option="unified_termination_contract",
            rationale="Keep one canonical termination contract across all four surfaces.",
            modules=("api", "missions", "shell", "observability"),
        ),
        modules=("api", "missions", "shell", "observability"),
        product_document_ref="product_document:mission-termination",
    )

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-termination",
        modules=("api", "missions", "shell", "observability"),
        goal="unify termination visibility",
        acceptance_criteria=("same termination signal is visible across all four surfaces",),
        product_document_ref="product_document:mission-termination",
        goal_brief_ref="goal_brief:mission-termination",
        architecture_document=architecture_document,
        architecture_document_ref="architecture_document:mission-termination",
        product_execution_mapping_ref="product_execution_mapping:mission-termination",
    )

    assert len(tree.nodes) == 17
    assert len(contracts) == 12
    integration_branch = next(
        node for node in tree.nodes if node.name == "cross-entry termination consistency branch"
    )
    assert integration_branch.children == (
        "mission-termination-T3",
        "mission-termination-T6",
        "mission-termination-T9",
        "mission-termination-T12",
    )
    assert integration_branch.branch_acceptance is not None
    assert integration_branch.branch_acceptance.acceptance_checks == (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_cross_entry_integration_probe; "
        "run_cross_entry_integration_probe()\"",
    )
    assert contracts[0].traceability.termination_contract_ref == (
        "architecture_document:mission-termination#unified_termination_contract"
    )
    assert contracts[0].acceptance != (
        "same termination signal is visible across all four surfaces",
    )
    assert "canonical termination fact" in " ".join(contracts[0].acceptance)
    assert "polling" in " ".join(contracts[1].acceptance)
    assert contracts[2].phase == TaskPhase.DOCUMENT


def test_build_foundation_plan_adds_contract_freeze_integration_branch_for_multi_module_slice(
) -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-contract",
        modules=("qa", "governance"),
        goal=(
            "Freeze one explicit approval contract and boundary rule across qa and governance "
            "without widening scope."
        ),
        acceptance_criteria=("reviewers can restate one shared definition without scope drift",),
    )

    assert len(contracts) == 6
    assert all(contract.plan_template == PlanTemplate.CONTRACT_FREEZE for contract in contracts)
    integration_branch = next(
        node for node in tree.nodes if node.name == "cross-module contract alignment branch"
    )
    assert integration_branch.children == (
        "mission-contract-T3",
        "mission-contract-T6",
    )
    assert integration_branch.branch_acceptance is not None
    assert integration_branch.branch_acceptance.acceptance_checks == (
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_contract_freeze_integration_probe; "
        "run_contract_freeze_integration_probe('qa', 'governance')\"",
    )


def test_build_foundation_plan_rejects_modules_outside_approved_architecture() -> None:
    service = PlanningService()
    architecture_document = service.build_architecture_document(
        product_document=ProductDocument(
            title="Build an app service",
            goal="Build an app service",
            problem_statement="Converge the first approved slice.",
            target_outcome="Approve one bounded app slice before execution.",
            user_value="Keep the first delivery auditable and small.",
            acceptance_criteria=("tests pass",),
            constraints=("no mock runtime mainline",),
            recommended_option="service_first_contract_slice",
            recommended_modules=("app",),
            decision_rationale="Prefer explicit app boundaries first.",
        ),
        mission_brief=MissionBrief(
            goal="Build an app service",
            in_scope=("app module",),
            acceptance_criteria=("tests pass",),
            coding_profile={"language": "python", "runtime": "3.11"},
        ),
        option_memo=OptionMemo(
            recommended_option="service_first_contract_slice",
            rationale="Prefer explicit app boundaries first.",
            modules=("app",),
        ),
        modules=("app",),
        product_document_ref="product_document:mission-123",
    )

    with pytest.raises(PlanningError, match="modules must be approved by architecture document"):
        service.build_foundation_plan(
            mission_id="mission-123",
            module="api",
            goal="bootstrap api module",
            acceptance_criteria=("tests pass",),
            architecture_document=architecture_document,
            architecture_document_ref="architecture_document:mission-123",
        )


def test_build_foundation_plan_backend_crud_template_returns_three_contracts() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="orders",
        goal="implement backend CRUD for orders repository",
        acceptance_criteria=("crud passes",),
        plan_template=PlanTemplate.BACKEND_CRUD,
    )

    assert len(tree.nodes) == 4
    assert len(contracts) == 3
    assert [contract.task_id for contract in contracts] == [
        "mission-123-T1",
        "mission-123-T2",
        "mission-123-T3",
    ]
    assert [contract.plan_template for contract in contracts] == [
        PlanTemplate.BACKEND_CRUD,
        PlanTemplate.BACKEND_CRUD,
        PlanTemplate.BACKEND_CRUD,
    ]
    assert contracts[0].filesystem_scope.owned_paths == (
        "src/codemesh/orders/",
        "tests/orders/",
    )
    assert contracts[1].filesystem_scope.owned_paths == (
        "src/codemesh/orders/",
        "tests/orders/",
    )
    assert contracts[1].depends_on == ("mission-123-T1",)
    assert contracts[2].depends_on == ("mission-123-T2",)
    branch_node = next(node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH)
    assert branch_node.children == ("mission-123-T1", "mission-123-T2", "mission-123-T3")


def test_build_foundation_plan_aligns_to_contract_freeze_architecture_when_selector_disagrees(
) -> None:
    default_service = PlanningService()
    architecture_document = default_service.build_architecture_document(
        product_document=ProductDocument(
            title="Freeze qa baseline debt contract",
            goal=(
                "Make repository QA baseline debt semantics explicit for the qa module "
                "and keep the implementation/doc/test loop inside the qa boundary."
            ),
            problem_statement="Semantics and boundary need one canonical contract.",
            target_outcome="One explicit baseline debt definition stays inside qa.",
            user_value="Contributors and reviewers share one contract and one boundary rule.",
            acceptance_criteria=(
                "repository QA keeps baseline debt outside touched scope explicit",
            ),
            constraints=("The only authorized boundary is qa.",),
            recommended_option="qa_baseline_debt_contract_freeze",
            recommended_modules=("qa",),
            decision_rationale="Freeze one shared baseline debt meaning inside qa.",
        ),
        mission_brief=MissionBrief(
            goal=(
                "Make repository QA baseline debt semantics explicit for the qa module "
                "and keep the implementation/doc/test loop inside the qa boundary."
            ),
            in_scope=("qa module",),
            acceptance_criteria=(
                "repository QA keeps baseline debt outside touched scope explicit",
            ),
            risk_boundaries=("scope drift must be rejected immediately",),
            coding_profile={"language": "python", "runtime": "3.11"},
        ),
        option_memo=OptionMemo(
            recommended_option="qa_baseline_debt_contract_freeze",
            rationale="Freeze one shared baseline debt meaning inside qa.",
            modules=("qa",),
        ),
        modules=("qa",),
        product_document_ref="product_document:mission-qa",
    )
    service = PlanningService(template_selector=BackendCrudSelector())

    _, contracts = service.build_foundation_plan(
        mission_id="mission-qa",
        module="qa",
        goal=architecture_document.goal,
        acceptance_criteria=architecture_document.acceptance_alignment,
        architecture_document=architecture_document,
        architecture_document_ref="architecture_document:mission-qa",
    )

    assert all(contract.plan_template == PlanTemplate.CONTRACT_FREEZE for contract in contracts)
    assert all(
        "Approved architecture explicitly asks for a contract-freeze decomposition"
        in contract.template_reason
        for contract in contracts
    )


def test_build_foundation_plan_cli_tool_template_returns_six_contracts() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="tooling",
        goal="ship cli workflow",
        acceptance_criteria=("cli help works",),
        plan_template="cli_tool",
    )

    assert len(tree.nodes) == 7
    assert len(contracts) == 6
    assert contracts[0].plan_template == PlanTemplate.CLI_TOOL
    expected_branch_scope = (
        "src/codemesh/tooling/",
        "tests/tooling/",
        "src/codemesh/tooling/PROCESS.md",
        "src/codemesh/tooling/README.md",
        "src/codemesh/__init__.py",
        "pyproject.toml",
        "README.md",
        "USAGE.md",
        "examples/",
    )
    assert contracts[0].filesystem_scope.owned_paths == (
        "src/codemesh/tooling/",
        "src/codemesh/__init__.py",
        "pyproject.toml",
    )
    assert contracts[1].filesystem_scope.owned_paths == ("src/codemesh/tooling/",)
    assert contracts[2].filesystem_scope.owned_paths == ("src/codemesh/tooling/",)
    assert contracts[3].filesystem_scope.owned_paths == (
        "README.md",
        "USAGE.md",
        "examples/",
    )
    assert contracts[4].filesystem_scope.owned_paths == ("tests/tooling/",)
    assert contracts[5].filesystem_scope.owned_paths == (
        "src/codemesh/tooling/PROCESS.md",
        "src/codemesh/tooling/README.md",
    )
    assert contracts[0].docs == (
        "src/codemesh/tooling/PROCESS.md",
        "src/codemesh/tooling/README.md",
        "README.md",
        "USAGE.md",
    )
    assert contracts[0].outputs == (
        "src/codemesh/tooling/",
        "src/codemesh/__init__.py",
        "pyproject.toml",
    )
    assert contracts[1].title == "implement tooling cli argument surface"
    assert contracts[2].title == "wire tooling command workflow"
    assert contracts[3].title == "ship tooling cli product docs and examples"
    assert contracts[3].outputs == (
        "README.md",
        "USAGE.md",
        "examples/",
    )
    assert contracts[4].depends_on == ("mission-123-T3", "mission-123-T4")
    assert contracts[4].outputs == (
        "tests/tooling/",
    )
    assert contracts[5].depends_on == ("mission-123-T5",)
    assert "sample input" in " ".join(contracts[4].acceptance)
    assert "verified CLI behavior" in " ".join(contracts[5].acceptance)
    branch_node = next(node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH)
    assert branch_node.children == (
        "mission-123-T1",
        "mission-123-T2",
        "mission-123-T3",
        "mission-123-T4",
        "mission-123-T5",
        "mission-123-T6",
    )
    assert branch_node.branch_acceptance is not None
    assert branch_node.branch_acceptance.scope == expected_branch_scope
    assert branch_node.branch_acceptance.acceptance_checks == (
        "PYTHONPATH=src python3 -c "
        "\"import importlib; importlib.import_module('codemesh.tooling')\"",
        "PYTHONPATH=src python3 -c "
        "\"from codemesh.planning.templates import run_cli_tool_product_branch_acceptance_probe; "
        "run_cli_tool_product_branch_acceptance_probe('tooling')\"",
    )


def test_cli_tool_product_branch_acceptance_probe_passes_with_complete_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    product_root = tmp_path
    module_root = product_root / "src" / "codemesh" / "tooling"
    tests_root = product_root / "tests" / "tooling"
    examples_root = product_root / "examples"

    module_root.mkdir(parents=True)
    tests_root.mkdir(parents=True)
    examples_root.mkdir(parents=True)

    (product_root / "src" / "codemesh" / "__init__.py").write_text(
        '__all__ = ["tooling"]\n',
        encoding="utf-8",
    )
    (module_root / "__init__.py").write_text("", encoding="utf-8")
    (module_root / "README.md").write_text("# tooling\n", encoding="utf-8")
    (module_root / "PROCESS.md").write_text("# process\n", encoding="utf-8")
    (tests_root / "test_cli.py").write_text(
        "def test_stub() -> None:\n    pass\n",
        encoding="utf-8",
    )
    (product_root / "README.md").write_text("# tooling\n", encoding="utf-8")
    (product_root / "USAGE.md").write_text("# usage\n", encoding="utf-8")
    (product_root / "pyproject.toml").write_text(
        "[project]\nname = \"tooling\"\n\n[project.scripts]\n"
        "tooling = \"codemesh.tooling.cli:main\"\n",
        encoding="utf-8",
    )
    (examples_root / "sample.md").write_text("# sample\n", encoding="utf-8")
    (examples_root / "expected.txt").write_text("expected\n", encoding="utf-8")

    monkeypatch.chdir(product_root)

    run_cli_tool_product_branch_acceptance_probe("tooling")


def test_build_foundation_plan_uses_injected_template_selector() -> None:
    service = PlanningService(template_selector=StubTemplateSelector())

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    assert len(tree.nodes) == 7
    assert len(contracts) == 6
    assert all(contract.plan_template == PlanTemplate.CLI_TOOL for contract in contracts)
    assert all(
        contract.template_reason == "stub selector forced cli path"
        for contract in contracts
    )
