from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from codemesh.shared import StrictModel, utc_now


class OperationStatus(StrEnum):
    INFO = "info"
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"


class OperationRecord(StrictModel):
    mission_id: str
    operation_id: int
    module: str
    entity: str
    verb: str
    event: str
    status: OperationStatus
    task_id: str | None = None
    gate_id: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    details: dict[str, Any] = Field(default_factory=dict)


class ModuleMetricsSummary(StrictModel):
    module: str
    total_count: int = 0
    info_count: int = 0
    started_count: int = 0
    succeeded_count: int = 0
    failed_count: int = 0
    blocked_count: int = 0
    trace_count: int = 0
    task_count: int = 0


class OperationDiagnosisSeverity(StrEnum):
    HEALTHY = "healthy"
    WARNING = "warning"
    CRITICAL = "critical"


class OperationDiagnosisSurface(StrEnum):
    TIMELINE = "timeline"
    REPOSITORY_QA_REPORT = "repository_qa_report"
    EXECUTION_REPORTS = "execution_reports"
    OPERATION_TRACE_TREE = "operation_trace_tree"
    GOVERNANCE = "governance"


class OperationDiagnosis(StrictModel):
    severity: OperationDiagnosisSeverity = OperationDiagnosisSeverity.HEALTHY
    recommended_surface: OperationDiagnosisSurface = OperationDiagnosisSurface.TIMELINE
    reason: str = "No failed or blocked operations detected."
    latest_failure_event: str | None = None
    latest_trace_id: str | None = None
    latest_task_id: str | None = None
    primary_inspect_selector: str = "timeline"
    suggested_inspect_selectors: tuple[str, ...] = ("timeline",)


class OperationMetricsSummary(StrictModel):
    mission_id: str
    total_count: int = 0
    info_count: int = 0
    started_count: int = 0
    succeeded_count: int = 0
    failed_count: int = 0
    blocked_count: int = 0
    trace_count: int = 0
    distinct_task_count: int = 0
    module_summaries: tuple[ModuleMetricsSummary, ...] = ()
    diagnosis: OperationDiagnosis = Field(default_factory=OperationDiagnosis)


class TraceMetricsSummary(StrictModel):
    mission_id: str
    trace_id: str
    root_span_id: str | None = None
    root_event: str | None = None
    root_status: OperationStatus | None = None
    latest_event: str | None = None
    latest_status: OperationStatus | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    total_count: int = 0
    info_count: int = 0
    started_count: int = 0
    succeeded_count: int = 0
    failed_count: int = 0
    blocked_count: int = 0
    task_ids: tuple[str, ...] = ()
    module_summaries: tuple[ModuleMetricsSummary, ...] = ()


class TraceSpanSummary(StrictModel):
    mission_id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None = None
    event: str
    module: str
    entity: str
    verb: str
    status: OperationStatus
    task_id: str | None = None
    gate_id: str | None = None
    created_at: datetime
    child_span_ids: tuple[str, ...] = ()
    details: dict[str, Any] = Field(default_factory=dict)


class TraceTreeSummary(StrictModel):
    mission_id: str
    trace_id: str
    root_span_id: str | None = None
    spans: tuple[TraceSpanSummary, ...] = ()
