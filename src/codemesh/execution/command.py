from __future__ import annotations

import json
import subprocess

from pydantic import ValidationError

from codemesh.execution.models import (
    CodexCliExecutionScope,
    CodexCliRequestEnvelope,
    CodexCliResponseEnvelope,
    ExecutionError,
    ExecutionReport,
    ExecutionRequest,
    ExecutionStatus,
    ExecutorFailureKind,
    RetryDirective,
)


class CommandCodexExecutor:
    def __init__(self, command: tuple[str, ...]) -> None:
        if not command:
            raise ExecutionError("command executor requires a non-empty command")
        self._command = command

    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        payload = request.model_dump(mode="json")
        return self._run_payload(payload, request)

    def _run_payload(
        self,
        payload: dict[str, object],
        request: ExecutionRequest,
    ) -> ExecutionReport:
        try:
            completed = subprocess.run(
                self._command,
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                cwd=request.codebase_root,
                check=False,
            )
        except OSError as exc:
            return self._blocked_report(
                request,
                f"command executor failed to start: {exc}",
                failure_kind=ExecutorFailureKind.COMMAND_START_FAILED,
            )

        if completed.returncode != 0:
            message = completed.stderr.strip() or completed.stdout.strip()
            if not message:
                message = f"command executor exited with code {completed.returncode}"
            return self._blocked_report(
                request,
                message,
                failure_kind=ExecutorFailureKind.COMMAND_EXIT_NONZERO,
            )

        stdout = completed.stdout.strip()
        if not stdout:
            return self._blocked_report(
                request,
                "command executor returned empty stdout",
                failure_kind=ExecutorFailureKind.EMPTY_STDOUT,
            )

        try:
            report_payload = json.loads(stdout)
        except json.JSONDecodeError:
            return self._blocked_report(
                request,
                "command executor returned invalid JSON",
                failure_kind=ExecutorFailureKind.INVALID_JSON,
            )

        if isinstance(report_payload, dict) and "report" in report_payload:
            try:
                return CodexCliResponseEnvelope.model_validate(report_payload).report
            except ValidationError:
                return self._blocked_report(
                    request,
                    "command executor returned an invalid response envelope",
                    failure_kind=ExecutorFailureKind.INVALID_RESPONSE_ENVELOPE,
                )
        try:
            return ExecutionReport.model_validate(report_payload)
        except ValidationError:
            return self._blocked_report(
                request,
                "command executor returned an invalid execution report payload",
                failure_kind=ExecutorFailureKind.INVALID_REPORT_PAYLOAD,
            )

    def _blocked_report(
        self,
        request: ExecutionRequest,
        reason: str,
        *,
        failure_kind: ExecutorFailureKind,
    ) -> ExecutionReport:
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.BLOCKED,
            summary=f"command executor blocked {request.task_id}",
            tests_run=request.contract.tests,
            decisions=(
                f"external command blocked: {self._command[0]}",
                f"executor failure kind: {failure_kind.value}",
            ),
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason=reason,
            executor_failure_kind=failure_kind,
        )


class CodexCliExecutor(CommandCodexExecutor):
    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        envelope = CodexCliRequestEnvelope(
            request=request,
            scope=CodexCliExecutionScope(
                owned_paths=request.contract.filesystem_scope.owned_paths,
                readable_paths=request.contract.filesystem_scope.readable_paths,
                forbidden_paths=request.contract.filesystem_scope.forbidden_paths,
                docs=request.contract.docs,
                tests=request.contract.tests,
                inputs=request.contract.inputs,
                outputs=request.contract.outputs,
            ),
        )
        return self._run_payload(envelope.model_dump(mode="json"), request)


__all__ = ["CodexCliExecutor", "CommandCodexExecutor"]
