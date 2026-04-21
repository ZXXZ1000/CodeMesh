from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, model_validator

from codemesh.architecture.models import ArchitectureViewpointCard, OssLeverageMemo
from codemesh.decision.models import (
    GoalBrief,
    MissionBrief,
    OptionMemo,
    ProductDocument,
    StrategicIntent,
    StrategicViewpointCard,
    ViewpointCard,
)
from codemesh.governance.models import (
    DecisionLogEntry,
    FailureRecord,
    GovernanceProposal,
    GovernanceSummary,
)
from codemesh.planning.models import ArchitectureDocument, ProductExecutionMapping
from codemesh.qa.models import AcceptanceSummary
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
    strategic_intent: StrategicIntent | None = None
    strategic_cards: tuple[StrategicViewpointCard, ...] = ()
    product_document: ProductDocument
    goal_brief: GoalBrief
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


class GoalAlignmentItem(StrictModel):
    claim: str
    evidence: tuple[str, ...] = ()
    status: CoverageStatus


class ReviewKind(StrEnum):
    VERIFICATION = "verification"
    VALIDATION = "validation"


class ReviewStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    BLOCKED = "blocked"


class UpwardReviewLayer(StrictModel):
    layer_id: str
    role: str
    review_kind: ReviewKind
    status: ReviewStatus
    summary: str
    evidence: tuple[str, ...] = ()
    guidance: tuple[str, ...] = ()
    artifact_refs: tuple[str, ...] = ()


class UpwardReviewChain(StrictModel):
    artifact_type: Literal["upward_review_chain"] = "upward_review_chain"
    version: int = 1
    overall_status: ReviewStatus
    overall_summary: str
    blocking_layer_ids: tuple[str, ...] = ()
    layers: tuple[UpwardReviewLayer, ...] = ()


class GateBChecklist(StrictModel):
    goal_alignment: tuple[GoalAlignmentItem, ...] = ()
    requirement_coverage: tuple[RequirementCoverageItem, ...] = ()
    risk_assessment: tuple[RiskAssessmentItem, ...] = ()
    documentation_check: tuple[DocumentationChecklistItem, ...] = ()


class GateBReviewPackage(StrictModel):
    product_document: ProductDocument
    oss_leverage_memo: OssLeverageMemo | None = None
    architecture_document: ArchitectureDocument
    product_execution_mapping: ProductExecutionMapping
    brief: MissionBrief
    option_memo: OptionMemo
    goal_brief_preview: GoalBrief
    cards: tuple[ArchitectureViewpointCard, ...] = ()
    gate_b_checklist: GateBChecklist = Field(default_factory=GateBChecklist)


class GateCReviewPackage(StrictModel):
    goal_brief: GoalBrief
    brief: MissionBrief
    acceptance: AcceptanceSummary
    governance: GovernanceSummary
    upward_review_chain: UpwardReviewChain | None = None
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


_MODEL_TYPES = globals()

UpwardReviewLayer.model_rebuild(_types_namespace=_MODEL_TYPES)
UpwardReviewChain.model_rebuild(_types_namespace=_MODEL_TYPES)
GateCReviewPackage.model_rebuild(_types_namespace=_MODEL_TYPES)
GatePacket.model_rebuild(_types_namespace=_MODEL_TYPES)
