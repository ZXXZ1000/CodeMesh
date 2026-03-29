from __future__ import annotations

from enum import StrEnum

from codemesh.shared import StrictModel


class RuntimeLayoutCategory(StrEnum):
    SOURCE_OF_TRUTH = "source_of_truth"
    EVIDENCE_LOG = "evidence_log"
    DERIVED_ARTIFACT = "derived_artifact"
    WORKING_SET = "working_set"
    PLACEHOLDER = "placeholder"


class RuntimeLayoutEntry(StrictModel):
    key: str
    path: str | None = None
    category: RuntimeLayoutCategory
    role: str
    required_for_resume: bool = False
    exists: bool | None = None


class RuntimeLayoutReport(StrictModel):
    mission_id: str
    project_root: str | None = None
    state_root: str | None = None
    entries: tuple[RuntimeLayoutEntry, ...] = ()
    source_of_truth_keys: tuple[str, ...] = ("state_json",)
    resume_read_order: tuple[str, ...] = ("state_json",)
    notes: tuple[str, ...] = (
        "state_json 是 mission 恢复的唯一真相源。",
        "operations.jsonl 是观测证据导出，缺失不会阻断 mission 恢复。",
        "patch/workspace 是执行现场与派生产物，不是恢复真相源。",
    )
    primary_inspect_selector: str = "runtime-layout"
    suggested_inspect_selectors: tuple[str, ...] = ("runtime-layout", "runtime-health")
    suggested_queries: tuple[str, ...] = (
        "inspect runtime-layout",
        "inspect runtime-health",
    )


__all__ = [
    "RuntimeLayoutCategory",
    "RuntimeLayoutEntry",
    "RuntimeLayoutReport",
]
