from __future__ import annotations

from pathlib import Path
from typing import Protocol

from codemesh.execution.models import (
    ExecutionError,
    ExecutionReport,
    ExecutionRequest,
    ExecutionStatus,
    ExecutorMode,
    RetryDirective,
)
from codemesh.planning import TaskContract


class CodexExecutor(Protocol):
    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        """Execute a task request and return an immutable execution report."""


class StubExecutor:
    def __init__(
        self,
        *,
        forced_status: ExecutionStatus = ExecutionStatus.SUCCEEDED,
        retry_directive: RetryDirective | None = None,
        blocked_reason: str | None = None,
        docs_updated: tuple[str, ...] = (),
        unresolved_risks: tuple[str, ...] = (),
    ) -> None:
        self._forced_status = forced_status
        self._retry_directive = retry_directive
        self._blocked_reason = blocked_reason
        self._docs_updated = docs_updated
        self._unresolved_risks = unresolved_risks

    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        if self._forced_status == ExecutionStatus.SUCCEEDED:
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"stub executor completed {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=(f"executed in {request.mode.value} mode",),
                docs_updated=self._docs_updated,
                unresolved_risks=self._unresolved_risks,
            )

        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=self._forced_status,
            summary=f"stub executor could not complete {request.task_id}",
            tests_run=request.contract.tests,
            decisions=(f"execution halted in {request.mode.value} mode",),
            docs_updated=self._docs_updated,
            unresolved_risks=self._unresolved_risks,
            retry_directive=self._retry_directive or RetryDirective.ESCALATE,
            blocked_reason=self._blocked_reason,
        )


class ExecutionService:
    def run(self, executor: CodexExecutor, request: ExecutionRequest) -> ExecutionReport:
        report = executor.execute(request)
        if report.task_id != request.task_id:
            raise ExecutionError("executor returned a report for the wrong task")
        return report


def build_execution_request(
    task_contract: TaskContract,
    *,
    mode: ExecutorMode = ExecutorMode.BUILD,
    codebase_root: str | Path = ".",
) -> ExecutionRequest:
    return ExecutionRequest(
        task_id=task_contract.task_id,
        contract=task_contract,
        mode=mode,
        codebase_root=str(Path(codebase_root)),
    )
