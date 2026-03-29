from __future__ import annotations

from enum import StrEnum

from codemesh.shared import StrictModel


class RuntimeHealthSeverity(StrEnum):
    HEALTHY = "healthy"
    WARNING = "warning"
    CRITICAL = "critical"


class RuntimeHealthCheckStatus(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class RuntimeHealthCheck(StrictModel):
    check_id: str
    status: RuntimeHealthCheckStatus
    severity: RuntimeHealthSeverity
    detail: str
    recommendation: str | None = None


class RuntimeHealthReport(StrictModel):
    mission_id: str
    severity: RuntimeHealthSeverity
    summary: str
    project_root: str | None = None
    state_root: str | None = None
    state_json_path: str | None = None
    operations_jsonl_path: str | None = None
    workspace_root: str | None = None
    patch_root: str | None = None
    checks: tuple[RuntimeHealthCheck, ...] = ()
    primary_inspect_selector: str = "runtime-health"
    suggested_inspect_selectors: tuple[str, ...] = ("runtime-health",)
    suggested_queries: tuple[str, ...] = ("inspect runtime-health",)


def aggregate_runtime_health_severity(
    checks: tuple[RuntimeHealthCheck, ...],
) -> RuntimeHealthSeverity:
    if any(check.status == RuntimeHealthCheckStatus.FAIL for check in checks):
        return RuntimeHealthSeverity.CRITICAL
    if any(check.status == RuntimeHealthCheckStatus.WARN for check in checks):
        return RuntimeHealthSeverity.WARNING
    return RuntimeHealthSeverity.HEALTHY


def build_runtime_health_guidance(
    severity: RuntimeHealthSeverity,
) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    if severity == RuntimeHealthSeverity.CRITICAL:
        return (
            "runtime-health",
            ("runtime-health", "workspaces", "operations-diagnosis"),
            (
                "inspect runtime-health",
                "inspect workspaces",
                "inspect operations-diagnosis",
            ),
        )
    if severity == RuntimeHealthSeverity.WARNING:
        return (
            "runtime-health",
            ("runtime-health", "operations-summary", "workspaces"),
            (
                "inspect runtime-health",
                "inspect operations-summary",
                "inspect workspaces",
            ),
        )
    return (
        "runtime-health",
        ("runtime-health", "operations-summary"),
        (
            "inspect runtime-health",
            "inspect operations-summary",
        ),
    )


__all__ = [
    "RuntimeHealthCheck",
    "RuntimeHealthCheckStatus",
    "RuntimeHealthReport",
    "RuntimeHealthSeverity",
    "aggregate_runtime_health_severity",
    "build_runtime_health_guidance",
]
