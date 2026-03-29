from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from codemesh.planning import TaskContract
from codemesh.shared import StrictModel


class ExecutionError(ValueError):
    pass


class ExecutorMode(StrEnum):
    BUILD = "build"
    VERIFY = "verify"
    REVIEW = "review"
    RESEARCH = "research"


class ExecutionStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"


class RetryDirective(StrEnum):
    RETRY = "retry"
    ESCALATE = "escalate"
    ABORT = "abort"


class AdapterFailureCategory(StrEnum):
    START_FAILED = "start_failed"
    TIMEOUT = "timeout"
    EXIT_NONZERO = "exit_nonzero"
    PROTOCOL = "protocol"


class ExecutorFailureKind(StrEnum):
    COMMAND_START_FAILED = "command_start_failed"
    COMMAND_TIMEOUT = "command_timeout"
    COMMAND_EXIT_NONZERO = "command_exit_nonzero"
    EMPTY_STDOUT = "empty_stdout"
    INVALID_JSON = "invalid_json"
    INVALID_RESPONSE_ENVELOPE = "invalid_response_envelope"
    INVALID_REPORT_PAYLOAD = "invalid_report_payload"


class ExecutionProtocolVersion(StrEnum):
    V1 = "codemesh.execution.v1"


class CommandRetryPolicy(StrictModel):
    max_retries: int = 0
    retryable_exit_codes: tuple[int, ...] = ()
    retry_on_timeout: bool = False
    backoff_seconds: float = 0.0

    @model_validator(mode="after")
    def validate_policy(self) -> CommandRetryPolicy:
        if self.max_retries < 0:
            raise ValueError("command retry policy max_retries must be non-negative")
        if self.backoff_seconds < 0:
            raise ValueError("command retry policy backoff_seconds must be non-negative")
        return self


class ExecutionRequest(StrictModel):
    task_id: str
    contract: TaskContract
    mode: ExecutorMode = ExecutorMode.BUILD
    context_summary: str | None = None
    codebase_root: str = "."

    @model_validator(mode="after")
    def validate_task_alignment(self) -> ExecutionRequest:
        if self.task_id != self.contract.task_id:
            raise ValueError("execution request task_id must match contract.task_id")
        return self


class ExecutionReport(StrictModel):
    task_id: str
    mode: ExecutorMode
    status: ExecutionStatus
    summary: str
    changed_files: tuple[str, ...] = ()
    patch_changed_files: tuple[str, ...] = ()
    patch_empty: bool | None = None
    patch_path: str | None = None
    tests_run: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()
    docs_updated: tuple[str, ...] = ()
    unresolved_risks: tuple[str, ...] = ()
    adapter_retry_count: int = 0
    adapter_attempt_count: int | None = None
    adapter_timeout_seconds: float | None = None
    adapter_failure_category: AdapterFailureCategory | None = None
    retry_directive: RetryDirective | None = None
    blocked_reason: str | None = None
    executor_failure_kind: ExecutorFailureKind | None = None

    @model_validator(mode="after")
    def validate_report(self) -> ExecutionReport:
        if self.adapter_retry_count < 0:
            raise ValueError("execution reports must not include a negative adapter_retry_count")
        if self.adapter_attempt_count is not None:
            if self.adapter_attempt_count <= 0:
                raise ValueError(
                    "execution reports must include a positive adapter_attempt_count"
                )
            if self.adapter_attempt_count < self.adapter_retry_count + 1:
                raise ValueError(
                    "execution reports must not include adapter_attempt_count "
                    "lower than retries + 1"
                )
        if self.adapter_timeout_seconds is not None and self.adapter_timeout_seconds <= 0:
            raise ValueError(
                "execution reports must not include a non-positive adapter_timeout_seconds"
            )
        if self.status == ExecutionStatus.SUCCEEDED:
            if (
                self.retry_directive is not None
                or self.blocked_reason is not None
                or self.adapter_failure_category is not None
                or self.executor_failure_kind is not None
            ):
                raise ValueError("successful execution reports must not include retry metadata")
            return self

        if self.retry_directive is None:
            raise ValueError("non-success execution reports must include a retry directive")
        if self.status == ExecutionStatus.BLOCKED and not self.blocked_reason:
            raise ValueError("blocked execution reports must include a blocked reason")
        return self


class CodexCliExecutionScope(StrictModel):
    owned_paths: tuple[str, ...] = ()
    readable_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    docs: tuple[str, ...] = ()
    tests: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


class CodexCliRequestEnvelope(StrictModel):
    protocol_version: ExecutionProtocolVersion = ExecutionProtocolVersion.V1
    executor: str = "codex_cli"
    request: ExecutionRequest
    scope: CodexCliExecutionScope = Field(default_factory=CodexCliExecutionScope)


class CodexCliResponseEnvelope(StrictModel):
    protocol_version: ExecutionProtocolVersion = ExecutionProtocolVersion.V1
    report: ExecutionReport
