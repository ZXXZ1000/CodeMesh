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


class ExecutorFailureKind(StrEnum):
    COMMAND_START_FAILED = "command_start_failed"
    COMMAND_EXIT_NONZERO = "command_exit_nonzero"
    EMPTY_STDOUT = "empty_stdout"
    INVALID_JSON = "invalid_json"
    INVALID_RESPONSE_ENVELOPE = "invalid_response_envelope"
    INVALID_REPORT_PAYLOAD = "invalid_report_payload"


class ExecutionProtocolVersion(StrEnum):
    V1 = "codemesh.execution.v1"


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
    retry_directive: RetryDirective | None = None
    blocked_reason: str | None = None
    executor_failure_kind: ExecutorFailureKind | None = None

    @model_validator(mode="after")
    def validate_report(self) -> ExecutionReport:
        if self.status == ExecutionStatus.SUCCEEDED:
            if (
                self.retry_directive is not None
                or self.blocked_reason is not None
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
