from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from codemesh.gates import GateDecision, GateName
from codemesh.governance import GovernanceSummary
from codemesh.planning import PlanTemplate
from codemesh.qa import AcceptanceSummary
from codemesh.shared import StrictModel, utc_now


class MissionStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    REJECTED = "rejected"


class MissionPhase(StrEnum):
    UNDERSTANDING = "understanding"
    DECIDING = "deciding"
    GATE_A_PENDING = "gate_a_pending"
    PLANNING = "planning"
    EXECUTING = "executing"
    GATE_B_PENDING = "gate_b_pending"
    GOVERNING = "governing"
    COMPLETED = "completed"
    REJECTED = "rejected"


class Mission(StrictModel):
    mission_id: str
    raw_request: str
    phase: MissionPhase = MissionPhase.UNDERSTANDING
    status: MissionStatus = MissionStatus.ACTIVE
    current_gate: GateName | None = None
    artifact_ids: tuple[str, ...] = ()
    gate_history: tuple[GateDecision, ...] = ()
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class MissionSnapshot(StrictModel):
    mission_id: str
    phase: MissionPhase
    status: MissionStatus
    current_gate: GateName | None = None
    artifact_ids: tuple[str, ...] = ()
    gate_history: tuple[GateDecision, ...] = ()
    created_at: datetime
    updated_at: datetime


class MissionArtifactRefs(StrictModel):
    mission_brief_id: str | None = None
    viewpoint_cards_id: str | None = None
    option_memo_id: str | None = None
    task_tree_id: str | None = None
    task_contract_ids: tuple[str, ...] = ()
    execution_report_ids: tuple[str, ...] = ()
    qa_report_ids: tuple[str, ...] = ()
    branch_acceptance_report_ids: tuple[str, ...] = ()
    repository_qa_report_id: str | None = None


class TaskInterventionRecord(StrictModel):
    action: str
    task_id: str
    branch_task_id: str | None = None
    waived_task_ids: tuple[str, ...] = ()
    blocked_task_ids: tuple[str, ...] = ()
    guidance: str | None = None
    decided_by: str = "human_founder"
    recorded_at: datetime = Field(default_factory=utc_now)


class MissionRecord(StrictModel):
    mission_snapshot: MissionSnapshot
    raw_request: str
    planning_modules: tuple[str, ...] = ()
    planning_template: PlanTemplate | None = None
    acceptance_summary: AcceptanceSummary
    governance_summary: GovernanceSummary
    artifact_refs: MissionArtifactRefs
    task_interventions: tuple[TaskInterventionRecord, ...] = ()
