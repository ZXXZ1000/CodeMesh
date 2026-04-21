from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class TuiMetricCard:
    label: str
    value: str
    tone: str = "neutral"
    hint: str | None = None


@dataclass(slots=True, frozen=True)
class TuiStageRailItem:
    stage: str
    name: str
    status: str
    active: bool = False
    detail: str | None = None


@dataclass(slots=True, frozen=True)
class TuiArtifactVersion:
    label: str
    current: bool = False


@dataclass(slots=True, frozen=True)
class TuiTaskRow:
    task_id: str
    title: str
    status: str
    module: str | None = None


@dataclass(slots=True, frozen=True)
class TuiTimelineEntry:
    timestamp: str
    title: str
    detail: str
    tone: str = "neutral"


@dataclass(slots=True, frozen=True)
class TuiEvidenceItem:
    label: str
    value: str
    detail: str | None = None
    tone: str = "neutral"


@dataclass(slots=True, frozen=True)
class TuiDashboardView:
    mission_title: str
    mission_subtitle: str
    live_status: str
    metrics: tuple[TuiMetricCard, ...] = ()
    stages: tuple[TuiStageRailItem, ...] = ()
    current_stage_title: str = ""
    current_stage_status: str = ""
    current_stage_summary: str = ""
    artifact_title: str = ""
    artifact_subtitle: str = ""
    artifact_versions: tuple[TuiArtifactVersion, ...] = ()
    artifact_body: str = ""
    artifact_notes: tuple[str, ...] = ()
    goal_brief_text: str = ""
    task_tree_text: str = ""
    task_rows: tuple[TuiTaskRow, ...] = ()
    timeline: tuple[TuiTimelineEntry, ...] = ()
    evidence: tuple[TuiEvidenceItem, ...] = ()
    blockers: tuple[str, ...] = ()
    next_action: str = ""
    system_status: str = ""
    quick_actions: tuple[str, ...] = ()


__all__ = [
    "TuiArtifactVersion",
    "TuiDashboardView",
    "TuiEvidenceItem",
    "TuiMetricCard",
    "TuiStageRailItem",
    "TuiTaskRow",
    "TuiTimelineEntry",
]
