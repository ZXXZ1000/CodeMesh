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


class UnavailableExecutor:
    def __init__(self, *, reason: str) -> None:
        self._reason = reason.strip() or "execution is not available"

    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.BLOCKED,
            summary=f"execution unavailable for {request.task_id}",
            tests_run=request.contract.tests,
            decisions=("no real executor was configured for this task",),
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason=self._reason,
        )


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
            changed_files = self._materialize_stub_outputs(request)
            docs_updated = self._docs_updated or (
                request.contract.execution_protocol.process_doc_path,
            )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"stub executor completed {request.task_id}",
                changed_files=changed_files or request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=(f"executed in {request.mode.value} mode",),
                docs_updated=docs_updated,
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

    def _materialize_stub_outputs(self, request: ExecutionRequest) -> tuple[str, ...]:
        codebase_root = Path(request.codebase_root)
        module_name = request.contract.module.strip()
        if not module_name:
            return ()

        changed_files = [
            *self._ensure_source_package(codebase_root, request.contract, module_name),
            *self._ensure_test_layout(codebase_root, request.contract),
        ]
        self._ensure_declared_docs(codebase_root, request.contract)
        return tuple(dict.fromkeys(changed_files))

    def _ensure_source_package(
        self,
        codebase_root: Path,
        contract: TaskContract,
        module_name: str,
    ) -> tuple[str, ...]:
        module_scope = f"src/codemesh/{module_name}/"
        if not self._path_is_owned(module_scope, contract):
            return ()

        module_root = codebase_root / module_scope.rstrip("/")
        module_root.mkdir(parents=True, exist_ok=True)
        init_path = module_root / "__init__.py"
        self._write_if_missing(
            init_path,
            f'"""Stub package for {module_name}.\"""\n\n__all__ = []\n',
        )
        return (init_path.relative_to(codebase_root).as_posix(),)

    def _ensure_test_layout(
        self,
        codebase_root: Path,
        contract: TaskContract,
    ) -> tuple[str, ...]:
        changed_files: list[str] = []
        for raw_test_path in contract.tests:
            if not self._path_is_owned(raw_test_path, contract):
                continue
            resolved = codebase_root / raw_test_path.rstrip("/")
            if raw_test_path.endswith("/"):
                resolved.mkdir(parents=True, exist_ok=True)
                stub_path = resolved / f"test_branch_stub_{contract.module}.py"
                self._write_if_missing(
                    stub_path,
                    "def test_stub():\n    assert True\n",
                )
                changed_files.append(stub_path.relative_to(codebase_root).as_posix())
                continue
            resolved.parent.mkdir(parents=True, exist_ok=True)
            self._write_if_missing(
                resolved,
                "def test_stub():\n    assert True\n",
            )
            changed_files.append(resolved.relative_to(codebase_root).as_posix())
        return tuple(dict.fromkeys(changed_files))

    def _ensure_declared_docs(self, codebase_root: Path, contract: TaskContract) -> None:
        for raw_doc_path in contract.docs:
            resolved = codebase_root / raw_doc_path
            resolved.parent.mkdir(parents=True, exist_ok=True)
            if resolved.name == "README.md":
                content = (
                    f"# {contract.module}\n\n"
                    "Stub module scaffold generated by StubExecutor.\n"
                )
            elif resolved.name == "PROCESS.md":
                content = (
                    "# PROCESS\n\n"
                    "- StubExecutor created the initial scaffold for this task.\n"
                )
            else:
                content = f"Stub artifact for {contract.task_id}.\n"
            self._write_if_missing(resolved, content)

    @staticmethod
    def _write_if_missing(path: Path, content: str) -> None:
        if path.exists():
            return
        path.write_text(content, encoding="utf-8")

    @staticmethod
    def _path_is_owned(path: str, contract: TaskContract) -> bool:
        normalized = path.rstrip("/")
        return any(
            normalized.startswith(rule.rstrip("/"))
            for rule in contract.filesystem_scope.owned_paths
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
    mode: ExecutorMode | None = None,
    codebase_root: str | Path = ".",
) -> ExecutionRequest:
    resolved_mode = mode or infer_execution_mode(task_contract)
    return ExecutionRequest(
        task_id=task_contract.task_id,
        contract=task_contract,
        mode=resolved_mode,
        codebase_root=str(Path(codebase_root)),
    )


def infer_execution_mode(task_contract: TaskContract) -> ExecutorMode:
    normalized_title = task_contract.title.strip().lower()
    if normalized_title.startswith("verify "):
        return ExecutorMode.VERIFY
    if normalized_title.startswith("review "):
        return ExecutorMode.REVIEW
    return ExecutorMode.BUILD
