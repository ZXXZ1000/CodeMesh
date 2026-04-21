from __future__ import annotations

import sys
from pathlib import Path

from codemesh.execution import (
    ExecutionReport,
    ExecutionService,
    ExecutionStatus,
    ExecutorMode,
    RetryDirective,
    StubExecutor,
    build_execution_request,
)
from codemesh.planning import (
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    TaskContract,
    TaskNode,
    TaskNodeType,
    Traceability,
)
from codemesh.qa import QAReport, QAService, QAStatus, RepositoryCheckConfig
from codemesh.qa.models import CheckStatus, RepositoryCommandCheck


def build_contract(task_id: str = "T-1") -> TaskContract:
    return TaskContract(
        task_id=task_id,
        title="bootstrap skeleton",
        goal="create package skeleton",
        module="app",
        scope_description=(
            "Create the app package skeleton and keep execution concerns "
            "out of this task."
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


def test_qa_service_accepts_successful_execution() -> None:
    contract = build_contract()
    report = ExecutionService().run(StubExecutor(), build_execution_request(contract))

    qa_report = QAService().evaluate_execution(contract, report)
    acceptance = QAService().summarize_acceptance(qa_report)

    assert qa_report.status == QAStatus.PASS
    assert qa_report.checks[1].name == "process_doc_updated"
    assert qa_report.checks[1].status == CheckStatus.PASS
    assert acceptance.accepted is True


def test_qa_service_marks_blocked_execution() -> None:
    contract = build_contract()
    report = ExecutionService().run(
        StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="need human input",
        ),
        build_execution_request(contract),
    )

    qa_report = QAService().evaluate_execution(contract, report)

    assert qa_report.status == QAStatus.BLOCKED
    assert qa_report.blocked_reason == "need human input"


def test_qa_service_marks_failed_execution() -> None:
    contract = build_contract()
    report = ExecutionService().run(
        StubExecutor(
            forced_status=ExecutionStatus.FAILED,
            retry_directive=RetryDirective.RETRY,
        ),
        build_execution_request(contract),
    )

    qa_report = QAService().evaluate_execution(contract, report)

    assert qa_report.status == QAStatus.FAIL


def test_qa_service_rejects_changes_outside_task_scope() -> None:
    contract = build_contract()
    report = ExecutionReport(
        task_id=contract.task_id,
        mode=ExecutorMode.BUILD,
        status=ExecutionStatus.SUCCEEDED,
        summary="executor touched another module",
        changed_files=("src/codemesh/execution/service.py",),
        tests_run=contract.tests,
        decisions=("wrote outside owned paths",),
    )

    qa_report = QAService().evaluate_execution(contract, report)

    assert qa_report.status == QAStatus.FAIL
    assert qa_report.checks[0].name == "filesystem_scope_compliance"
    assert qa_report.checks[0].status.value == "fail"


def test_qa_service_allows_declared_docs_outside_owned_paths() -> None:
    contract = build_contract()
    report = ExecutionReport(
        task_id=contract.task_id,
        mode=ExecutorMode.BUILD,
        status=ExecutionStatus.SUCCEEDED,
        summary="executor updated module docs",
        patch_changed_files=(
            "src/codemesh/app/PROCESS.md",
            "src/codemesh/app/README.md",
        ),
        docs_updated=(
            "src/codemesh/app/PROCESS.md",
            "src/codemesh/app/README.md",
        ),
        tests_run=contract.tests,
        decisions=("updated public module docs",),
    )

    qa_report = QAService().evaluate_execution(contract, report)

    assert qa_report.status == QAStatus.PASS
    assert qa_report.checks[0].name == "filesystem_scope_compliance"
    assert qa_report.checks[0].status.value == "pass"


def test_qa_service_rejects_success_without_process_doc_update() -> None:
    contract = build_contract()
    report = ExecutionReport(
        task_id=contract.task_id,
        mode=ExecutorMode.BUILD,
        status=ExecutionStatus.SUCCEEDED,
        summary="executor changed code without documenting the cycle",
        changed_files=("src/codemesh/app/__init__.py",),
        tests_run=contract.tests,
        decisions=("updated package surface only",),
    )

    qa_report = QAService().evaluate_execution(contract, report)

    assert qa_report.status == QAStatus.FAIL
    assert qa_report.checks[1].name == "process_doc_updated"
    assert qa_report.checks[1].status == CheckStatus.FAIL


def test_qa_service_evaluates_branch_acceptance_from_child_reports() -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=(f"{sys.executable} -c \"print('branch ok')\"",),
        ),
    )
    child_contract = build_contract()
    child_report = ExecutionService().run(StubExecutor(), build_execution_request(child_contract))
    child_qa_report = qa_service.evaluate_execution(child_contract, child_report)

    branch_report = qa_service.evaluate_branch_acceptance(
        branch_node,
        (child_qa_report,),
        working_directory=Path.cwd(),
    )

    assert branch_report.status == QAStatus.PASS
    assert branch_report.branch_task_id == "B-1"
    assert branch_report.checks[0].status == CheckStatus.PASS
    assert branch_report.checks[0].exit_code == 0
    assert branch_report.checks[0].stdout == "branch ok"
    assert branch_report.checks[0].working_directory == Path.cwd().as_posix()


def test_qa_service_branch_acceptance_fails_on_command_failure(tmp_path: Path) -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=(
                (
                    f"{sys.executable} -c "
                    "\"import sys; sys.stderr.write('branch boom'); "
                    "raise SystemExit(7)\""
                ),
            ),
        ),
    )
    child_contract = build_contract()
    child_report = ExecutionService().run(StubExecutor(), build_execution_request(child_contract))
    child_qa_report = qa_service.evaluate_execution(child_contract, child_report)

    branch_report = qa_service.evaluate_branch_acceptance(
        branch_node,
        (child_qa_report,),
        working_directory=tmp_path,
    )

    assert branch_report.status == QAStatus.FAIL
    assert branch_report.checks[0].status == CheckStatus.FAIL
    assert branch_report.checks[0].exit_code == 7
    assert branch_report.checks[0].stderr == "branch boom"
    assert branch_report.checks[0].working_directory == tmp_path.as_posix()


def test_qa_service_branch_acceptance_blocks_when_command_cannot_start(
    tmp_path: Path,
) -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=("definitely-not-a-real-command",),
        ),
    )
    child_contract = build_contract()
    child_report = ExecutionService().run(StubExecutor(), build_execution_request(child_contract))
    child_qa_report = qa_service.evaluate_execution(child_contract, child_report)

    branch_report = qa_service.evaluate_branch_acceptance(
        branch_node,
        (child_qa_report,),
        working_directory=tmp_path,
    )

    assert branch_report.status == QAStatus.BLOCKED
    assert branch_report.blocked_reason is not None
    assert branch_report.checks[0].status == CheckStatus.BLOCKED
    assert branch_report.checks[0].stderr is not None
    assert branch_report.checks[0].working_directory == tmp_path.as_posix()


def test_qa_service_branch_acceptance_short_circuits_on_child_failure() -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=("definitely-not-a-real-command",),
        ),
    )
    child_qa_report = QAReport(
        task_id="T-1",
        status=QAStatus.FAIL,
        summary="child failed",
        checks=(),
    )

    branch_report = qa_service.evaluate_branch_acceptance(branch_node, (child_qa_report,))

    assert branch_report.status == QAStatus.FAIL
    assert branch_report.checks[0].name == "child_qa_reports"
    assert branch_report.checks[0].status == CheckStatus.FAIL


def test_qa_service_branch_acceptance_short_circuits_on_child_blocked() -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=("definitely-not-a-real-command",),
        ),
    )
    child_qa_report = QAReport(
        task_id="T-1",
        status=QAStatus.BLOCKED,
        summary="child blocked",
        checks=(),
        blocked_reason="needs input",
    )

    branch_report = qa_service.evaluate_branch_acceptance(branch_node, (child_qa_report,))

    assert branch_report.status == QAStatus.BLOCKED
    assert branch_report.checks == ()
    assert branch_report.blocked_reason == "one or more child tasks are blocked"


def test_qa_service_composes_pass_module_delivery_bundle() -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=(f"{sys.executable} -c \"print('branch ok')\"",),
        ),
    )
    child_contract = build_contract()
    child_report = ExecutionService().run(StubExecutor(), build_execution_request(child_contract))
    child_qa_report = qa_service.evaluate_execution(child_contract, child_report)
    branch_report = qa_service.evaluate_branch_acceptance(
        branch_node,
        (child_qa_report,),
        working_directory=Path.cwd(),
    )

    bundle = qa_service.compose_module_delivery_bundle(
        branch_node=branch_node,
        contracts_by_task_id={"T-1": child_contract},
        execution_reports_by_task_id={"T-1": child_report},
        qa_reports_by_task_id={"T-1": child_qa_report},
        branch_report=branch_report,
        contract_ids_by_task_id={"T-1": "mission-001:task_contract:T-1"},
        execution_report_ids_by_task_id={"T-1": "mission-001:execution_report:T-1"},
        qa_report_ids_by_task_id={"T-1": "mission-001:qa_report:T-1"},
        branch_acceptance_report_id="mission-001:branch_acceptance_report:B-1",
    )

    assert bundle.status == QAStatus.PASS
    assert bundle.module == "app"
    assert bundle.branch_acceptance_status == QAStatus.PASS
    assert bundle.child_deliveries[0].task_id == "T-1"
    assert bundle.child_deliveries[0].execution_status == ExecutionStatus.SUCCEEDED
    assert bundle.send_back_guidance == ()


def test_qa_service_composes_blocked_module_delivery_bundle_with_send_back_guidance() -> None:
    qa_service = QAService()
    branch_node = TaskNode(
        task_id="B-1",
        name="foundation branch",
        node_type=TaskNodeType.BRANCH,
        children=("T-1",),
        branch_acceptance=BranchAcceptance(
            acceptance_checks=("definitely-not-a-real-command",),
        ),
    )
    child_contract = build_contract()
    child_report = ExecutionService().run(
        StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="need human input",
        ),
        build_execution_request(child_contract),
    )
    child_qa_report = qa_service.evaluate_execution(child_contract, child_report)
    branch_report = qa_service.evaluate_branch_acceptance(branch_node, (child_qa_report,))

    bundle = qa_service.compose_module_delivery_bundle(
        branch_node=branch_node,
        contracts_by_task_id={"T-1": child_contract},
        execution_reports_by_task_id={"T-1": child_report},
        qa_reports_by_task_id={"T-1": child_qa_report},
        branch_report=branch_report,
    )

    assert bundle.status == QAStatus.BLOCKED
    assert bundle.blocked_reason is not None
    assert bundle.send_back_guidance
    assert any("unblock child tasks" in item for item in bundle.send_back_guidance)


def test_qa_service_evaluate_repository_returns_structured_report(tmp_path: Path) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
        config=RepositoryCheckConfig(max_python_file_lines=5),
    )

    assert report.status == QAStatus.PASS
    assert len(report.checks) == 5
    assert report.config.max_python_file_lines == 5


def test_qa_service_evaluate_repository_allows_baseline_line_limit_debt_outside_touched_scope(
    tmp_path: Path,
) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    oversized_file = tmp_path / "src" / "pkg" / "legacy.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    oversized_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    oversized_file.write_text(
        "\n".join("VALUE = 1" for _ in range(6)) + "\n",
        encoding="utf-8",
    )
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file, oversized_file),
        init_files=(init_file,),
        config=RepositoryCheckConfig(max_python_file_lines=5),
        touched_python_files=(source_file,),
    )

    line_limit_check = next(
        check for check in report.checks if check.name == "python_file_line_limit"
    )
    assert report.status == QAStatus.PASS
    assert line_limit_check.status == CheckStatus.PASS
    assert "baseline debt outside touched scope" in line_limit_check.detail


def test_qa_service_evaluate_repository_can_fail_on_domain_purity(tmp_path: Path) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("import requests\nVALUE = 1\n", encoding="utf-8")
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
        config=RepositoryCheckConfig(forbidden_domain_imports=("requests",)),
    )

    assert report.status == QAStatus.FAIL
    assert any(
        check.name == "domain_purity" and check.status.value == "fail"
        for check in report.checks
    )


def test_qa_service_evaluate_repository_can_run_command_checks(tmp_path: Path) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
        config=RepositoryCheckConfig(
            command_working_directory=str(tmp_path),
            command_checks=(
                RepositoryCommandCheck(
                    name="command_success",
                    command=(sys.executable, "-c", "print('qa command ok')"),
                ),
            ),
        ),
    )

    command_check = next(check for check in report.checks if check.name == "command_success")
    assert report.status == QAStatus.PASS
    assert command_check.status == CheckStatus.PASS
    assert command_check.command == (sys.executable, "-c", "print('qa command ok')")
    assert command_check.stdout == "qa command ok"


def test_qa_service_evaluate_repository_marks_failed_command_checks(tmp_path: Path) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
        config=RepositoryCheckConfig(
            command_working_directory=str(tmp_path),
            command_checks=(
                RepositoryCommandCheck(
                    name="command_fail",
                    command=(
                        sys.executable,
                        "-c",
                        "import sys; sys.stderr.write('boom'); raise SystemExit(3)",
                    ),
                ),
            ),
        ),
    )

    command_check = next(check for check in report.checks if check.name == "command_fail")
    assert report.status == QAStatus.FAIL
    assert command_check.status == CheckStatus.FAIL
    assert command_check.exit_code == 3
    assert command_check.stderr == "boom"


def test_qa_service_evaluate_repository_marks_blocked_command_checks(tmp_path: Path) -> None:
    qa_service = QAService()
    test_file = tmp_path / "tests" / "test_alpha.py"
    source_file = tmp_path / "src" / "pkg" / "domain" / "model.py"
    init_file = tmp_path / "src" / "pkg" / "__init__.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.parent.mkdir(parents=True, exist_ok=True)
    init_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text("def test_alpha():\n    assert True\n", encoding="utf-8")
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    init_file.write_text("__all__ = ['VALUE']\n", encoding="utf-8")

    report = qa_service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
        config=RepositoryCheckConfig(
            command_working_directory=str(tmp_path),
            command_checks=(
                RepositoryCommandCheck(
                    name="command_blocked",
                    command=("definitely-not-a-real-command",),
                ),
            ),
        ),
    )

    command_check = next(check for check in report.checks if check.name == "command_blocked")
    assert report.status == QAStatus.BLOCKED
    assert command_check.status == CheckStatus.BLOCKED
    assert command_check.stderr is not None
