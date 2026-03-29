from __future__ import annotations

import pytest
from pydantic import ValidationError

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
    Traceability,
)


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
    assert contract.execution_protocol.process_doc_path == "src/codemesh/app/PROCESS.md"
    assert contract.merge_policy.strategy == MergeStrategy.TASK_BRANCH
    assert contract.plan_template is None
    assert contract.scope_description.startswith("Create the app package skeleton")


def test_select_template_picks_backend_crud_for_backend_requirements() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="build backend CRUD endpoints with repository persistence",
        modules=("orders",),
        acceptance_criteria=("create/read/update/delete works",),
    )

    assert selection.plan_template == PlanTemplate.BACKEND_CRUD
    assert "backend CRUD" in selection.template_reason


def test_select_template_picks_cli_tool_for_cli_preferences() -> None:
    service = PlanningService()

    selection = service.select_template(
        goal="bootstrap task runner",
        modules=("shell",),
        acceptance_criteria=("cli help output works",),
    )

    assert selection.plan_template == PlanTemplate.CLI_TOOL
    assert "CLI-oriented" in selection.template_reason


def test_build_foundation_plan_defaults_to_library_package_for_compatibility() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    assert len(tree.nodes) == 3
    assert len(contracts) == 2
    assert contracts[0].task_id == "mission-123-T1"
    assert contracts[0].plan_template == PlanTemplate.LIBRARY_PACKAGE
    assert contracts[1].depends_on == ("mission-123-T1",)
    assert contracts[1].template_reason is not None


def test_build_foundation_plan_supports_multiple_modules_with_library_template() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        modules=("app", "api"),
        goal="bootstrap service modules",
        acceptance_criteria=("tests pass",),
    )

    assert len(tree.nodes) == 6
    assert len(contracts) == 4
    assert [contract.module for contract in contracts] == ["app", "app", "api", "api"]
    assert [contract.plan_template for contract in contracts] == [
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
        PlanTemplate.LIBRARY_PACKAGE,
    ]
    assert contracts[2].task_id == "mission-123-T3"
    assert contracts[3].depends_on == ("mission-123-T3",)
    branch_nodes = [node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH]
    assert len(branch_nodes) == 2
    assert branch_nodes[1].children == ("mission-123-T3", "mission-123-T4")
    assert branch_nodes[1].branch_acceptance is not None
    assert branch_nodes[1].branch_acceptance.scope == ("src/codemesh/api/", "tests/api/")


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
    assert contracts[1].depends_on == ("mission-123-T1",)
    assert contracts[2].depends_on == ("mission-123-T2",)
    branch_node = next(node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH)
    assert branch_node.children == ("mission-123-T1", "mission-123-T2", "mission-123-T3")


def test_build_foundation_plan_cli_tool_template_returns_three_contracts() -> None:
    service = PlanningService()

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="tooling",
        goal="ship cli workflow",
        acceptance_criteria=("cli help works",),
        plan_template="cli_tool",
    )

    assert len(tree.nodes) == 4
    assert len(contracts) == 3
    assert contracts[0].plan_template == PlanTemplate.CLI_TOOL
    assert contracts[1].title == "wire tooling command workflow"
    assert contracts[2].depends_on == ("mission-123-T2",)
    branch_node = next(node for node in tree.nodes if node.node_type == TaskNodeType.BRANCH)
    assert branch_node.children == ("mission-123-T1", "mission-123-T2", "mission-123-T3")


def test_build_foundation_plan_uses_injected_template_selector() -> None:
    service = PlanningService(template_selector=StubTemplateSelector())

    tree, contracts = service.build_foundation_plan(
        mission_id="mission-123",
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    assert len(tree.nodes) == 4
    assert len(contracts) == 3
    assert all(contract.plan_template == PlanTemplate.CLI_TOOL for contract in contracts)
    assert all(
        contract.template_reason == "stub selector forced cli path"
        for contract in contracts
    )
