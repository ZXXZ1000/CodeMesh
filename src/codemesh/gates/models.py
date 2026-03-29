from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from codemesh.decision.models import MissionBrief, OptionMemo, ViewpointCard
from codemesh.execution.models import ExecutionReport
from codemesh.governance.models import (
    DecisionLogEntry,
    FailureRecord,
    GovernanceProposal,
    GovernanceSummary,
)
from codemesh.planning.models import TaskTree
from codemesh.qa.models import (
    AcceptanceSummary,
    BranchAcceptanceReport,
    QAReport,
    RepositoryQAReport,
)
from codemesh.shared import StrictModel, utc_now


class GateName(StrEnum):
    GATE_A = "gate_a"
    GATE_B = "gate_b"
    GATE_C = "gate_c"


class GateStatus(StrEnum):
    IDLE = "idle"
    WAITING = "waiting"
    DECIDED = "decided"


class GateAction(StrEnum):
    APPROVE = "approve"
    REVISE = "revise"
    REJECT = "reject"


class GateDecision(StrictModel):
    gate: GateName
    action: GateAction
    comments: str | None = None
    decided_by: str = "human_founder"
    decided_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def validate_revision_comment(self) -> GateDecision:
        if self.action == GateAction.REVISE and not self.comments:
            raise ValueError("revise decisions must include comments")
        return self


class GateSnapshot(StrictModel):
    gate: GateName
    status: GateStatus
    last_decision: GateDecision | None = None


class GateAReviewPackage(StrictModel):
    brief: MissionBrief
    option_memo: OptionMemo
    cards: tuple[ViewpointCard, ...]


class CoverageStatus(StrEnum):
    COVERED = "covered"
    PARTIAL = "partial"
    UNCOVERED = "uncovered"


class RiskSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DocumentationStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"


class RequirementCoverageItem(StrictModel):
    criterion: str
    evidence: tuple[str, ...] = ()
    status: CoverageStatus


class RiskAssessmentItem(StrictModel):
    risk: str
    source: str
    severity: RiskSeverity


class DocumentationChecklistItem(StrictModel):
    item: str
    status: DocumentationStatus


class GateBChecklist(StrictModel):
    requirement_coverage: tuple[RequirementCoverageItem, ...] = ()
    risk_assessment: tuple[RiskAssessmentItem, ...] = ()
    documentation_check: tuple[DocumentationChecklistItem, ...] = ()


class GateBReviewPackage(StrictModel):
    brief: MissionBrief
    option_memo: OptionMemo
    task_tree: TaskTree | None = None
    execution_reports: tuple[ExecutionReport, ...] = ()
    qa_reports: tuple[QAReport, ...] = ()
    branch_acceptance_reports: tuple[BranchAcceptanceReport, ...] = ()
    repository_qa_report: RepositoryQAReport | None = None
    acceptance: AcceptanceSummary
    gate_b_checklist: GateBChecklist = Field(default_factory=GateBChecklist)


class GateCReviewPackage(StrictModel):
    governance: GovernanceSummary
    decision_log: tuple[DecisionLogEntry, ...] = ()
    failure_registry: tuple[FailureRecord, ...] = ()
    proposals: tuple[GovernanceProposal, ...] = ()


class GatePacket(StrictModel):
    mission_id: str
    gate: GateName
    status: GateStatus
    current_phase: str
    current_gate: GateName | None = None
    allowed_actions: tuple[GateAction, ...] = ()
    summary: str
    artifact_refs: dict[str, Any] = Field(default_factory=dict)
    decision_history: tuple[GateDecision, ...] = ()
    review_package: GateAReviewPackage | GateBReviewPackage | GateCReviewPackage
    last_decision: GateDecision | None = None
