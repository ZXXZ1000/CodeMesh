from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Mapping
from pathlib import Path

from codemesh.execution import ExecutionReport, ExecutionStatus
from codemesh.planning import TaskContract, TaskNode, TaskNodeType
from codemesh.qa.models import (
    AcceptanceSummary,
    BranchAcceptanceReport,
    CheckResult,
    CheckStatus,
    ModuleDeliveryBundle,
    ModuleTaskDelivery,
    QAReport,
    QAStatus,
    RepositoryCheckConfig,
    RepositoryCommandCheck,
    RepositoryQAReport,
)
from codemesh.qa.repository_checks import RepositoryCheckService


class QAService:
    _ENV_ASSIGNMENT_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")

    def __init__(self, repository_checks: RepositoryCheckService | None = None) -> None:
        self._repository_checks = repository_checks or RepositoryCheckService()

    def evaluate_execution(self, contract: TaskContract, report: ExecutionReport) -> QAReport:
        if report.status == ExecutionStatus.BLOCKED:
            return QAReport(
                task_id=report.task_id,
                status=QAStatus.BLOCKED,
                summary=f"execution blocked for {report.task_id}",
                checks=(
                    CheckResult(
                        name="execution",
                        status=CheckStatus.BLOCKED,
                        detail=report.summary,
                    ),
                ),
                evidence=report.decisions,
                blocked_reason=report.blocked_reason,
            )

        if report.status == ExecutionStatus.FAILED:
            return QAReport(
                task_id=report.task_id,
                status=QAStatus.FAIL,
                summary=f"execution failed for {report.task_id}",
                checks=(
                    CheckResult(
                        name="execution",
                        status=CheckStatus.FAIL,
                        detail=report.summary,
                    ),
                ),
                evidence=report.decisions,
            )

        scope_check = self._evaluate_scope_compliance(contract, report)
        process_doc_check = self._evaluate_process_doc_closure(contract, report)
        test_checks = tuple(
            CheckResult(name=test_target, status=CheckStatus.PASS, detail="declared test target")
            for test_target in contract.tests
        )
        checks = (scope_check, process_doc_check, *test_checks)
        if scope_check.status == CheckStatus.FAIL or process_doc_check.status == CheckStatus.FAIL:
            failed_check_names = ", ".join(
                check.name
                for check in (scope_check, process_doc_check)
                if check.status == CheckStatus.FAIL
            )
            return QAReport(
                task_id=report.task_id,
                status=QAStatus.FAIL,
                summary=(
                    f"qa rejected {report.task_id} because required delivery checks failed: "
                    f"{failed_check_names}"
                ),
                checks=checks,
                evidence=self._build_execution_evidence(report),
            )
        return QAReport(
            task_id=report.task_id,
            status=QAStatus.PASS,
            summary=f"qa accepted {report.task_id}",
            checks=checks,
            evidence=self._build_execution_evidence(report),
        )

    def summarize_acceptance(self, report: QAReport) -> AcceptanceSummary:
        return AcceptanceSummary(
            accepted=report.status == QAStatus.PASS,
            criteria=tuple(check.name for check in report.checks),
            notes=(report.summary,),
        )

    def evaluate_branch_acceptance(
        self,
        branch_node: TaskNode,
        child_reports: tuple[QAReport, ...],
        *,
        working_directory: Path | None = None,
    ) -> BranchAcceptanceReport:
        if branch_node.branch_acceptance is None:
            raise ValueError(
                "branch acceptance evaluation requires a branch node "
                "with acceptance rules"
            )

        child_task_ids = tuple(report.task_id for report in child_reports)
        expected_children = set(branch_node.children)
        received_children = set(child_task_ids)
        if expected_children != received_children:
            missing = sorted(expected_children - received_children)
            return BranchAcceptanceReport(
                branch_task_id=branch_node.task_id,
                status=QAStatus.BLOCKED,
                summary=f"branch acceptance blocked for {branch_node.task_id}",
                child_task_ids=child_task_ids,
                checks=(),
                blocked_reason=f"missing child qa reports: {', '.join(missing)}",
            )

        if any(report.status == QAStatus.BLOCKED for report in child_reports):
            return BranchAcceptanceReport(
                branch_task_id=branch_node.task_id,
                status=QAStatus.BLOCKED,
                summary=f"branch acceptance blocked for {branch_node.task_id}",
                child_task_ids=child_task_ids,
                checks=(),
                blocked_reason="one or more child tasks are blocked",
            )

        if any(report.status != QAStatus.PASS for report in child_reports):
            return BranchAcceptanceReport(
                branch_task_id=branch_node.task_id,
                status=QAStatus.FAIL,
                summary=f"branch acceptance failed for {branch_node.task_id}",
                child_task_ids=child_task_ids,
                checks=(
                    CheckResult(
                        name="child_qa_reports",
                        status=CheckStatus.FAIL,
                        detail="one or more child qa reports did not pass",
                    ),
                ),
            )

        resolved_working_directory = self._resolve_branch_command_working_directory(
            working_directory
        )
        checks = tuple(
            self._run_branch_acceptance_check(
                check_name,
                working_directory=resolved_working_directory,
            )
            for check_name in branch_node.branch_acceptance.acceptance_checks
        )
        status = self._derive_branch_acceptance_status(checks)
        summary = self._build_branch_acceptance_summary(
            branch_task_id=branch_node.task_id,
            checks=checks,
            status=status,
        )
        blocked_reason = self._build_branch_acceptance_blocked_reason(checks)
        return BranchAcceptanceReport(
            branch_task_id=branch_node.task_id,
            status=status,
            summary=summary,
            child_task_ids=child_task_ids,
            checks=checks,
            blocked_reason=blocked_reason,
        )

    def compose_module_delivery_bundle(
        self,
        *,
        branch_node: TaskNode,
        contracts_by_task_id: Mapping[str, TaskContract],
        execution_reports_by_task_id: Mapping[str, ExecutionReport],
        qa_reports_by_task_id: Mapping[str, QAReport],
        branch_report: BranchAcceptanceReport,
        contract_ids_by_task_id: Mapping[str, str] | None = None,
        execution_report_ids_by_task_id: Mapping[str, str] | None = None,
        qa_report_ids_by_task_id: Mapping[str, str] | None = None,
        branch_acceptance_report_id: str | None = None,
    ) -> ModuleDeliveryBundle:
        if branch_node.node_type != TaskNodeType.BRANCH:
            raise ValueError("module delivery bundles require a branch node")
        if branch_report.branch_task_id != branch_node.task_id:
            raise ValueError("branch acceptance report does not match the branch node")

        contract_ids_by_task_id = contract_ids_by_task_id or {}
        execution_report_ids_by_task_id = execution_report_ids_by_task_id or {}
        qa_report_ids_by_task_id = qa_report_ids_by_task_id or {}

        module_names: set[str] = set()
        child_deliveries: list[ModuleTaskDelivery] = []
        review_findings: list[str] = []
        send_back_guidance: list[str] = []
        failed_tasks: list[str] = []
        blocked_tasks: list[str] = []
        missing_evidence: list[str] = []

        for child_task_id in branch_node.children:
            contract = contracts_by_task_id.get(child_task_id)
            if contract is None:
                raise ValueError(
                    f"branch {branch_node.task_id} is missing task contract {child_task_id}"
                )
            module_names.add(contract.module)
            execution_report = execution_reports_by_task_id.get(child_task_id)
            qa_report = qa_reports_by_task_id.get(child_task_id)
            child_deliveries.append(
                ModuleTaskDelivery(
                    task_id=child_task_id,
                    contract_id=contract_ids_by_task_id.get(child_task_id),
                    execution_report_id=execution_report_ids_by_task_id.get(child_task_id),
                    qa_report_id=qa_report_ids_by_task_id.get(child_task_id),
                    execution_status=(
                        execution_report.status if execution_report is not None else None
                    ),
                    qa_status=qa_report.status if qa_report is not None else None,
                    execution_summary=(
                        execution_report.summary if execution_report is not None else None
                    ),
                    qa_summary=qa_report.summary if qa_report is not None else None,
                )
            )
            if execution_report is None:
                missing_evidence.append(f"{child_task_id}:execution")
                review_findings.append(f"missing execution report for {child_task_id}")
            elif execution_report.status != ExecutionStatus.SUCCEEDED:
                review_findings.append(
                    f"execution for {child_task_id} ended with {execution_report.status.value}"
                )
                if execution_report.status == ExecutionStatus.BLOCKED:
                    blocked_tasks.append(child_task_id)
                else:
                    failed_tasks.append(child_task_id)

            if qa_report is None:
                missing_evidence.append(f"{child_task_id}:qa")
                review_findings.append(f"missing QA report for {child_task_id}")
            elif qa_report.status != QAStatus.PASS:
                review_findings.append(
                    f"QA for {child_task_id} ended with {qa_report.status.value}"
                )
                if qa_report.status == QAStatus.BLOCKED:
                    blocked_tasks.append(child_task_id)
                else:
                    failed_tasks.append(child_task_id)

        module_name = next(iter(module_names))
        if len(module_names) != 1:
            review_findings.append(
                "branch groups mixed child modules: " + ", ".join(sorted(module_names))
            )

        if branch_report.status != QAStatus.PASS:
            review_findings.append(branch_report.summary)
        if branch_report.blocked_reason:
            review_findings.append(
                f"branch acceptance blocked: {branch_report.blocked_reason}"
            )
        failed_checks = tuple(
            check.name for check in branch_report.checks if check.status == CheckStatus.FAIL
        )
        blocked_checks = tuple(
            check.name for check in branch_report.checks if check.status == CheckStatus.BLOCKED
        )
        if failed_checks:
            review_findings.append(
                "branch acceptance failed checks: " + ", ".join(failed_checks)
            )
        if blocked_checks:
            review_findings.append(
                "branch acceptance blocked checks: " + ", ".join(blocked_checks)
            )

        blocked_reason: str | None = None
        if missing_evidence:
            status = QAStatus.BLOCKED
            blocked_reason = "missing child evidence: " + ", ".join(missing_evidence)
            send_back_guidance.append(
                "restore missing child execution/QA evidence before escalating this module"
            )
        elif blocked_tasks or branch_report.status == QAStatus.BLOCKED:
            status = QAStatus.BLOCKED
            blocked_reason = (
                "module delivery is blocked because child or branch review is blocked"
            )
            if blocked_tasks:
                send_back_guidance.append(
                    "unblock child tasks and rerun delivery review: "
                    + ", ".join(sorted(set(blocked_tasks)))
                )
            if branch_report.blocked_reason:
                send_back_guidance.append(
                    "fix branch acceptance command or environment: "
                    + branch_report.blocked_reason
                )
        elif failed_tasks or branch_report.status == QAStatus.FAIL:
            status = QAStatus.FAIL
            if failed_tasks:
                send_back_guidance.append(
                    "revise failed child tasks and rerun module review: "
                    + ", ".join(sorted(set(failed_tasks)))
                )
            if failed_checks:
                send_back_guidance.append(
                    "fix branch acceptance failures and regenerate the module bundle"
                )
        else:
            status = QAStatus.PASS

        if status == QAStatus.PASS:
            summary = (
                f"module delivery bundle accepted for {module_name} via {branch_node.task_id}"
            )
        elif status == QAStatus.BLOCKED:
            summary = (
                f"module delivery bundle blocked for {module_name} via {branch_node.task_id}"
            )
        else:
            summary = (
                f"module delivery bundle failed for {module_name} via {branch_node.task_id}"
            )

        return ModuleDeliveryBundle(
            module=module_name,
            branch_task_id=branch_node.task_id,
            status=status,
            summary=summary,
            child_deliveries=tuple(child_deliveries),
            branch_acceptance_report_id=branch_acceptance_report_id,
            branch_acceptance_status=branch_report.status,
            branch_acceptance_summary=branch_report.summary,
            review_findings=tuple(dict.fromkeys(review_findings)),
            send_back_guidance=tuple(dict.fromkeys(send_back_guidance)),
            blocked_reason=blocked_reason,
        )

    def run_repository_checks(
        self,
        *,
        test_files: tuple[Path, ...],
        python_files: tuple[Path, ...],
        init_files: tuple[Path, ...],
    ) -> tuple[CheckResult, ...]:
        return self.evaluate_repository(
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
        ).checks

    def evaluate_repository(
        self,
        *,
        test_files: tuple[Path, ...],
        python_files: tuple[Path, ...],
        init_files: tuple[Path, ...],
        config: RepositoryCheckConfig | None = None,
        touched_python_files: tuple[Path, ...] | None = None,
    ) -> RepositoryQAReport:
        return self._repository_checks.evaluate_repository(
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
            config=config,
            touched_python_files=touched_python_files,
        )

    def build_repository_config(
        self,
        *,
        max_python_file_lines: int = 2000,
        command_working_directory: str | None = None,
        command_checks: tuple[RepositoryCommandCheck, ...] = (),
        domain_path_markers: tuple[str, ...] = ("domain",),
        forbidden_domain_imports: tuple[str, ...] = (
            "requests",
            "httpx",
            "aiohttp",
            "urllib",
            "sqlite3",
            "sqlalchemy",
            "asyncpg",
            "psycopg",
            "subprocess",
            "socket",
        ),
    ) -> RepositoryCheckConfig:
        return RepositoryCheckConfig(
            max_python_file_lines=max_python_file_lines,
            command_working_directory=command_working_directory,
            command_checks=command_checks,
            domain_path_markers=domain_path_markers,
            forbidden_domain_imports=forbidden_domain_imports,
        )

    def _evaluate_scope_compliance(
        self,
        contract: TaskContract,
        report: ExecutionReport,
    ) -> CheckResult:
        changed_paths = tuple(
            dict.fromkeys(
                (
                    *report.patch_changed_files,
                    *report.changed_files,
                    *report.docs_updated,
                )
            )
        )
        if not changed_paths:
            return CheckResult(
                name="filesystem_scope_compliance",
                status=CheckStatus.PASS,
                detail="no changed files reported",
            )

        violations = tuple(
            path
            for path in changed_paths
            if not self._is_allowed_change(path, contract)
        )
        if violations:
            return CheckResult(
                name="filesystem_scope_compliance",
                status=CheckStatus.FAIL,
                detail=f"changed files escaped allowed scope: {', '.join(violations)}",
            )
        return CheckResult(
            name="filesystem_scope_compliance",
            status=CheckStatus.PASS,
            detail="all changed files stayed within owned paths or declared docs",
        )

    def _evaluate_process_doc_closure(
        self,
        contract: TaskContract,
        report: ExecutionReport,
    ) -> CheckResult:
        process_doc_path = contract.execution_protocol.process_doc_path
        if process_doc_path in report.docs_updated:
            return CheckResult(
                name="process_doc_updated",
                status=CheckStatus.PASS,
                detail=f"required process doc updated: {process_doc_path}",
            )
        return CheckResult(
            name="process_doc_updated",
            status=CheckStatus.FAIL,
            detail=f"required process doc was not updated: {process_doc_path}",
        )

    def _build_execution_evidence(self, report: ExecutionReport) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                (
                    *report.patch_changed_files,
                    *report.changed_files,
                    *report.docs_updated,
                    *report.decisions,
                )
            )
        )

    def _is_allowed_change(self, changed_path: str, contract: TaskContract) -> bool:
        allowed_paths = (
            *contract.filesystem_scope.owned_paths,
            *contract.docs,
        )
        return any(self._path_matches_rule(changed_path, rule) for rule in allowed_paths)

    def _path_matches_rule(self, changed_path: str, rule: str) -> bool:
        normalized_path = changed_path.strip()
        normalized_rule = rule.strip()
        if not normalized_path or not normalized_rule:
            return False
        if normalized_rule.endswith("/"):
            return normalized_path.startswith(normalized_rule)
        return normalized_path == normalized_rule

    def _resolve_branch_command_working_directory(
        self,
        working_directory: Path | None,
    ) -> Path:
        if working_directory is None:
            return Path.cwd().resolve()
        return Path(working_directory).expanduser().resolve()

    def _run_branch_acceptance_check(
        self,
        command_text: str,
        *,
        working_directory: Path,
    ) -> CheckResult:
        env_overrides, command = self._parse_branch_acceptance_command(command_text)
        if not command:
            return CheckResult(
                name=command_text,
                status=CheckStatus.BLOCKED,
                detail="branch acceptance command is empty",
                command=env_overrides,
                working_directory=working_directory.as_posix(),
                stderr="branch acceptance command is empty",
            )

        execution_environment = os.environ.copy()
        for assignment in env_overrides:
            key, value = assignment.split("=", maxsplit=1)
            execution_environment[key] = value

        try:
            completed = subprocess.run(
                command,
                cwd=working_directory,
                env=execution_environment,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            return CheckResult(
                name=command_text,
                status=CheckStatus.BLOCKED,
                detail=f"branch acceptance command could not start: {exc}",
                command=(*env_overrides, *command),
                working_directory=working_directory.as_posix(),
                stderr=str(exc),
            )

        stdout = completed.stdout.strip() or None
        stderr = completed.stderr.strip() or None
        if completed.returncode == 0:
            return CheckResult(
                name=command_text,
                status=CheckStatus.PASS,
                detail="branch acceptance command passed",
                command=(*env_overrides, *command),
                working_directory=working_directory.as_posix(),
                exit_code=completed.returncode,
                stdout=stdout,
                stderr=stderr,
            )
        return CheckResult(
            name=command_text,
            status=CheckStatus.FAIL,
            detail=(
                "branch acceptance command failed "
                f"with exit code {completed.returncode}"
            ),
            command=(*env_overrides, *command),
            working_directory=working_directory.as_posix(),
            exit_code=completed.returncode,
            stdout=stdout,
            stderr=stderr,
        )

    def _parse_branch_acceptance_command(
        self,
        command_text: str,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        tokens = tuple(shlex.split(command_text))
        env_assignments: list[str] = []
        command_tokens: list[str] = []
        for token in tokens:
            if not command_tokens and self._ENV_ASSIGNMENT_PATTERN.match(token):
                env_assignments.append(token)
                continue
            command_tokens.append(token)
        return tuple(env_assignments), tuple(command_tokens)

    def _derive_branch_acceptance_status(
        self,
        checks: tuple[CheckResult, ...],
    ) -> QAStatus:
        if any(check.status == CheckStatus.FAIL for check in checks):
            return QAStatus.FAIL
        if any(check.status == CheckStatus.BLOCKED for check in checks):
            return QAStatus.BLOCKED
        return QAStatus.PASS

    def _build_branch_acceptance_summary(
        self,
        *,
        branch_task_id: str,
        checks: tuple[CheckResult, ...],
        status: QAStatus,
    ) -> str:
        passed = sum(1 for check in checks if check.status == CheckStatus.PASS)
        blocked = sum(1 for check in checks if check.status == CheckStatus.BLOCKED)
        if status == QAStatus.PASS:
            return (
                f"branch acceptance passed for {branch_task_id} "
                f"({passed}/{len(checks)} checks)"
            )
        if status == QAStatus.BLOCKED:
            return (
                f"branch acceptance blocked for {branch_task_id} "
                f"({blocked}/{len(checks)} blocked)"
            )
        return (
            f"branch acceptance failed for {branch_task_id} "
            f"({passed}/{len(checks)} passed)"
        )

    def _build_branch_acceptance_blocked_reason(
        self,
        checks: tuple[CheckResult, ...],
    ) -> str | None:
        blocked_checks = tuple(
            check.name for check in checks if check.status == CheckStatus.BLOCKED
        )
        if not blocked_checks:
            return None
        return (
            "one or more branch acceptance commands could not start: "
            + ", ".join(blocked_checks)
        )
