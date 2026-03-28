from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

from codemesh.execution import ExecutionReport, ExecutionStatus
from codemesh.planning import TaskContract, TaskNode
from codemesh.qa.models import (
    AcceptanceSummary,
    BranchAcceptanceReport,
    CheckResult,
    CheckStatus,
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
        test_checks = tuple(
            CheckResult(name=test_target, status=CheckStatus.PASS, detail="declared test target")
            for test_target in contract.tests
        )
        checks = (scope_check, *test_checks)
        if scope_check.status == CheckStatus.FAIL:
            return QAReport(
                task_id=report.task_id,
                status=QAStatus.FAIL,
                summary=(
                    f"qa rejected {report.task_id} because changed files "
                    "escaped the task scope"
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
    ) -> RepositoryQAReport:
        return self._repository_checks.evaluate_repository(
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
            config=config,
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
