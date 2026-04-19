from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from codemesh.execution.models import ExecutionStatus
from codemesh.shared import StrictModel, utc_now


class QAError(ValueError):
    pass


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"


class QAStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"


class CheckResult(StrictModel):
    name: str
    status: CheckStatus
    detail: str
    command: tuple[str, ...] = ()
    working_directory: str | None = None
    exit_code: int | None = None
    stdout: str | None = None
    stderr: str | None = None


class RepositoryCommandCheck(StrictModel):
    name: str
    command: tuple[str, ...]

    @model_validator(mode="after")
    def validate_command_check(self) -> RepositoryCommandCheck:
        if not self.command:
            raise ValueError("repository command checks require a non-empty command")
        return self


class RepositoryCheckConfig(StrictModel):
    max_python_file_lines: int = 2000
    command_working_directory: str | None = None
    command_checks: tuple[RepositoryCommandCheck, ...] = ()
    domain_path_markers: tuple[str, ...] = ("domain",)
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
    )


class RepositoryQAReport(StrictModel):
    status: QAStatus
    summary: str
    checks: tuple[CheckResult, ...] = ()
    checked_at: datetime = Field(default_factory=utc_now)
    config: RepositoryCheckConfig = Field(default_factory=RepositoryCheckConfig)

    @model_validator(mode="after")
    def validate_report(self) -> RepositoryQAReport:
        if not self.checks:
            raise ValueError("repository qa reports must include at least one check")
        return self


class QAReport(StrictModel):
    task_id: str
    status: QAStatus
    summary: str
    checks: tuple[CheckResult, ...] = ()
    evidence: tuple[str, ...] = ()
    blocked_reason: str | None = None

    @model_validator(mode="after")
    def validate_report(self) -> QAReport:
        if self.status == QAStatus.BLOCKED and not self.blocked_reason:
            raise ValueError("blocked qa reports must include a blocked reason")
        return self


class BranchAcceptanceReport(StrictModel):
    branch_task_id: str
    status: QAStatus
    summary: str
    child_task_ids: tuple[str, ...] = ()
    checks: tuple[CheckResult, ...] = ()
    blocked_reason: str | None = None

    @model_validator(mode="after")
    def validate_report(self) -> BranchAcceptanceReport:
        if self.status == QAStatus.BLOCKED and not self.blocked_reason:
            raise ValueError("blocked branch acceptance reports must include a blocked reason")
        return self


class ModuleTaskDelivery(StrictModel):
    task_id: str
    contract_id: str | None = None
    execution_report_id: str | None = None
    qa_report_id: str | None = None
    execution_status: ExecutionStatus | None = None
    qa_status: QAStatus | None = None
    execution_summary: str | None = None
    qa_summary: str | None = None


class ModuleDeliveryBundle(StrictModel):
    artifact_type: Literal["module_delivery_bundle"] = "module_delivery_bundle"
    version: int = 1
    module: str
    branch_task_id: str
    status: QAStatus
    summary: str
    child_deliveries: tuple[ModuleTaskDelivery, ...] = Field(min_length=1)
    branch_acceptance_report_id: str | None = None
    branch_acceptance_status: QAStatus | None = None
    branch_acceptance_summary: str | None = None
    review_findings: tuple[str, ...] = ()
    send_back_guidance: tuple[str, ...] = ()
    blocked_reason: str | None = None

    @model_validator(mode="after")
    def validate_bundle(self) -> ModuleDeliveryBundle:
        if self.status == QAStatus.BLOCKED and not self.blocked_reason:
            raise ValueError("blocked module delivery bundles must include a blocked reason")
        return self


class AcceptanceSummary(StrictModel):
    accepted: bool
    criteria: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
