from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass

from pydantic import ValidationError

from codemesh.execution.models import (
    AdapterFailureCategory,
    CodexCliExecutionScope,
    CodexCliRequestEnvelope,
    CodexCliResponseEnvelope,
    CommandRetryPolicy,
    ExecutionError,
    ExecutionReport,
    ExecutionRequest,
    ExecutionStatus,
    ExecutorFailureKind,
    RetryDirective,
)

DEFAULT_EXECUTOR_ENV = {
    "PYTHONDONTWRITEBYTECODE": "1",
}


@dataclass(frozen=True)
class _AttemptFailure:
    reason: str
    failure_kind: ExecutorFailureKind
    failure_category: AdapterFailureCategory
    retry_directive: RetryDirective
    retryable: bool = False


class CommandCodexExecutor:
    def __init__(
        self,
        command: tuple[str, ...],
        *,
        timeout_seconds: float | None = None,
        max_retries: int = 0,
        retryable_exit_codes: tuple[int, ...] = (),
        retry_on_timeout: bool = False,
        backoff_seconds: float = 0.0,
    ) -> None:
        if not command:
            raise ExecutionError("command executor requires a non-empty command")
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ExecutionError("command executor timeout_seconds must be greater than zero")
        self._command = command
        self._timeout_seconds = timeout_seconds
        self._retry_policy = CommandRetryPolicy(
            max_retries=max_retries,
            retryable_exit_codes=retryable_exit_codes,
            retry_on_timeout=retry_on_timeout,
            backoff_seconds=backoff_seconds,
        )

    def execute(self, request: ExecutionRequest) -> ExecutionReport:
        payload = request.model_dump(mode="json")
        return self._run_payload(payload, request)

    def _run_payload(
        self,
        payload: dict[str, object],
        request: ExecutionRequest,
    ) -> ExecutionReport:
        retry_count = 0
        attempt_count = 0
        while True:
            attempt_count += 1
            outcome = self._run_attempt(payload, request)
            if isinstance(outcome, ExecutionReport):
                return self._finalize_report(
                    outcome,
                    adapter_retry_count=retry_count,
                    adapter_attempt_count=attempt_count,
                )
            if not self._should_retry(outcome, retry_count):
                return self._blocked_report(
                    request,
                    outcome.reason,
                    failure_kind=outcome.failure_kind,
                    failure_category=outcome.failure_category,
                    retry_directive=outcome.retry_directive,
                    adapter_retry_count=retry_count,
                    adapter_attempt_count=attempt_count,
                )
            retry_count += 1
            self._sleep_before_retry()

    def _run_attempt(
        self,
        payload: dict[str, object],
        request: ExecutionRequest,
    ) -> ExecutionReport | _AttemptFailure:
        try:
            env = dict(os.environ)
            for key, value in DEFAULT_EXECUTOR_ENV.items():
                env.setdefault(key, value)
            completed = subprocess.run(
                self._command,
                input=json.dumps(payload, ensure_ascii=False),
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                cwd=request.codebase_root,
                env=env,
                check=False,
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            timeout_value = self._timeout_seconds
            detail = "unknown"
            if timeout_value is not None:
                detail = f"{timeout_value:g} seconds"
            return _AttemptFailure(
                reason=f"command executor timed out after {detail}",
                failure_kind=ExecutorFailureKind.COMMAND_TIMEOUT,
                failure_category=AdapterFailureCategory.TIMEOUT,
                retry_directive=RetryDirective.RETRY,
                retryable=self._retry_policy.retry_on_timeout,
            )
        except OSError as exc:
            return _AttemptFailure(
                reason=f"command executor failed to start: {exc}",
                failure_kind=ExecutorFailureKind.COMMAND_START_FAILED,
                failure_category=AdapterFailureCategory.START_FAILED,
                retry_directive=RetryDirective.ESCALATE,
            )

        if completed.returncode != 0:
            message = completed.stderr.strip() or completed.stdout.strip()
            if not message:
                message = f"command executor exited with code {completed.returncode}"
            retryable = completed.returncode in self._retry_policy.retryable_exit_codes
            return _AttemptFailure(
                reason=message,
                failure_kind=ExecutorFailureKind.COMMAND_EXIT_NONZERO,
                failure_category=AdapterFailureCategory.EXIT_NONZERO,
                retry_directive=(
                    RetryDirective.RETRY if retryable else RetryDirective.ESCALATE
                ),
                retryable=retryable,
            )

        stdout = completed.stdout.strip()
        if not stdout:
            return _AttemptFailure(
                reason="command executor returned empty stdout",
                failure_kind=ExecutorFailureKind.EMPTY_STDOUT,
                failure_category=AdapterFailureCategory.PROTOCOL,
                retry_directive=RetryDirective.ESCALATE,
            )

        try:
            report_payload = json.loads(stdout)
        except json.JSONDecodeError:
            return _AttemptFailure(
                reason="command executor returned invalid JSON",
                failure_kind=ExecutorFailureKind.INVALID_JSON,
                failure_category=AdapterFailureCategory.PROTOCOL,
                retry_directive=RetryDirective.ESCALATE,
            )

        if isinstance(report_payload, dict) and "report" in report_payload:
            try:
                return CodexCliResponseEnvelope.model_validate(report_payload).report
            except ValidationError:
                return _AttemptFailure(
                    reason="command executor returned an invalid response envelope",
                    failure_kind=ExecutorFailureKind.INVALID_RESPONSE_ENVELOPE,
                    failure_category=AdapterFailureCategory.PROTOCOL,
                    retry_directive=RetryDirective.ESCALATE,
                )
        try:
            return ExecutionReport.model_validate(report_payload)
        except ValidationError:
            return _AttemptFailure(
                reason="command executor returned an invalid execution report payload",
                failure_kind=ExecutorFailureKind.INVALID_REPORT_PAYLOAD,
                failure_category=AdapterFailureCategory.PROTOCOL,
                retry_directive=RetryDirective.ESCALATE,
            )

    def _should_retry(self, outcome: _AttemptFailure, retry_count: int) -> bool:
        return outcome.retryable and retry_count < self._retry_policy.max_retries

    def _finalize_report(
        self,
        report: ExecutionReport,
        *,
        adapter_retry_count: int,
        adapter_attempt_count: int,
    ) -> ExecutionReport:
        combined_retry_count = report.adapter_retry_count + adapter_retry_count
        combined_attempt_count = (report.adapter_attempt_count or 0) + adapter_attempt_count
        resolved_timeout_seconds = report.adapter_timeout_seconds
        if resolved_timeout_seconds is None:
            resolved_timeout_seconds = self._timeout_seconds

        updates: dict[str, object] = {}
        if combined_retry_count != report.adapter_retry_count:
            updates["adapter_retry_count"] = combined_retry_count
        if combined_attempt_count != report.adapter_attempt_count:
            updates["adapter_attempt_count"] = combined_attempt_count
        if resolved_timeout_seconds != report.adapter_timeout_seconds:
            updates["adapter_timeout_seconds"] = resolved_timeout_seconds
        if not updates:
            return report
        return report.model_copy(update=updates)

    def _sleep_before_retry(self) -> None:
        if self._retry_policy.backoff_seconds <= 0:
            return
        time.sleep(self._retry_policy.backoff_seconds)

    def _blocked_report(
        self,
        request: ExecutionRequest,
        reason: str,
        *,
        failure_kind: ExecutorFailureKind,
        failure_category: AdapterFailureCategory,
        retry_directive: RetryDirective = RetryDirective.ESCALATE,
        adapter_retry_count: int = 0,
        adapter_attempt_count: int = 1,
    ) -> ExecutionReport:
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.BLOCKED,
            summary=f"command executor blocked {request.task_id}",
            tests_run=request.contract.tests,
            decisions=(
                f"external command blocked: {self._command[0]}",
                f"adapter failure category: {failure_category.value}",
                f"executor failure kind: {failure_kind.value}",
                f"adapter retries attempted: {adapter_retry_count}",
                f"adapter attempts executed: {adapter_attempt_count}",
            ),
            adapter_retry_count=adapter_retry_count,
            adapter_attempt_count=adapter_attempt_count,
            adapter_timeout_seconds=self._timeout_seconds,
            adapter_failure_category=failure_category,
            retry_directive=retry_directive,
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
