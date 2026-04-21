from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from codemesh.gates import GateAction
from codemesh.planning import PlanTemplate
from codemesh.shared import StrictModel

WORKSPACE_RECOVERY_ACTIONS = ("retry", "cleanup")


class MissionCreateRequest(StrictModel):
    requirement: str = Field(min_length=1)
    module: str | None = None
    modules: tuple[str, ...] | None = None
    plan_template: PlanTemplate | None = None

    @model_validator(mode="after")
    def validate_module_inputs(self) -> MissionCreateRequest:
        if self.module is not None and self.modules is not None:
            raise ValueError("provide either module or modules, not both")
        return self


class GateDecisionRequest(StrictModel):
    action: GateAction
    comments: str | None = None
    decided_by: str = "human_founder"


class ProposalDecisionRequest(StrictModel):
    action: GateAction
    comments: str | None = None
    decided_by: str = "human_founder"

    @model_validator(mode="after")
    def validate_action(self) -> ProposalDecisionRequest:
        if self.action == GateAction.REVISE:
            raise ValueError("proposal decisions only support approve or reject")
        return self


class WorkspaceRecoveryRequest(StrictModel):
    action: str
    comments: str | None = None
    decided_by: str = "human_founder"

    @model_validator(mode="after")
    def validate_action(self) -> WorkspaceRecoveryRequest:
        if self.action not in WORKSPACE_RECOVERY_ACTIONS:
            allowed = ", ".join(WORKSPACE_RECOVERY_ACTIONS)
            raise ValueError(
                f"workspace recovery action must be one of: {allowed}"
            )
        return self


class TaskInterventionRequest(StrictModel):
    action: str
    guidance: str | None = None
    patch_content: str | None = None
    decided_by: str = "human_founder"

    @model_validator(mode="after")
    def validate_action(self) -> TaskInterventionRequest:
        allowed = {
            "manual_fix",
            "retry_with_guidance",
            "skip",
            "abort_branch",
        }
        if self.action not in allowed:
            choices = ", ".join(sorted(allowed))
            raise ValueError(
                f"task intervene action must be one of: {choices}"
            )
        return self


class MissionResponse(StrictModel):
    mission_id: str
    status: str
    phase: str
    current_gate: str | None = None
    artifact_ids: tuple[str, ...] = ()
    gate_history: tuple[dict[str, Any], ...] = ()
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MissionListResponse(StrictModel):
    missions: tuple[MissionResponse, ...]


class PublicApiResponse(StrictModel):
    version: str
    public_api: tuple[str, ...]


class ArtifactPayloadResponse(StrictModel):
    mission_id: str
    payload: Any


class MissionTimelineResponse(StrictModel):
    mission_id: str
    events: tuple[dict[str, Any], ...]


class MissionStageCode(StrEnum):
    S0 = "S0"
    S1 = "S1"
    S2 = "S2"
    S3 = "S3"
    S4 = "S4"
    S5 = "S5"


class MissionStageStatus(StrEnum):
    NOT_STARTED = "not_started"
    RUNNING = "running"
    WAITING_HUMAN_APPROVAL = "waiting_human_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class MissionStageItem(StrictModel):
    stage: MissionStageCode
    name: str
    status: MissionStageStatus
    main_artifact_id: str | None = None
    approval_id: str | None = None
    blocked_by: str | None = None


class MissionStagesResponse(StrictModel):
    mission_id: str
    stages: tuple[MissionStageItem, ...]


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REVISION_REQUESTED = "revision_requested"
    REJECTED = "rejected"


class ApprovalType(StrEnum):
    PRODUCT_DOCUMENT = "product_document_approval"
    ARCHITECTURE_DOCUMENT = "architecture_document_approval"
    GOVERNANCE = "governance_approval"


class ApprovalChecklistItem(StrictModel):
    key: str
    label: str
    status: str
    detail: str | None = None


class ApprovalSummaryResponse(StrictModel):
    approval_id: str
    mission_id: str
    type: ApprovalType
    status: ApprovalStatus
    gate: str
    stage: MissionStageCode
    title: str
    artifact_id: str | None = None


class ApprovalListResponse(StrictModel):
    items: tuple[ApprovalSummaryResponse, ...]


class ApprovalDetailResponse(ApprovalSummaryResponse):
    summary: str
    artifact_type: str | None = None
    artifact_refs: tuple[str, ...] = ()
    allowed_decisions: tuple[str, ...] = ()
    checklist: tuple[ApprovalChecklistItem, ...] = ()


class ExecutionTaskStatus(StrEnum):
    NOT_STARTED = "not_started"
    RUNNING = "running"
    BLOCKED = "blocked"
    FAILED = "failed"
    COMPLETED = "completed"


class ExecutionTaskSummary(StrictModel):
    task_id: str
    title: str
    module: str | None = None
    status: ExecutionTaskStatus


class MissionExecutionSummaryResponse(StrictModel):
    mission_id: str
    status: ExecutionTaskStatus
    summary: str
    total_tasks: int
    completed: int = 0
    running: int = 0
    blocked: int = 0
    failed: int = 0
    not_started: int = 0
    current_tasks: tuple[ExecutionTaskSummary, ...] = ()


class IntegrityStatus(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"


class MissionIntegrityResponse(StrictModel):
    mission_id: str
    real_ai_required: bool = True
    mock_or_stub_detected: bool = False
    silent_fallback_detected: bool = False
    status: IntegrityStatus
    runtime_health_severity: str
    configured_executor_kind: str
    summary: str
    issues: tuple[str, ...] = ()


class ArtifactLifecycleStatus(StrEnum):
    CURRENT = "current"
    SUPERSEDED = "superseded"


class ArtifactLibraryItemResponse(StrictModel):
    artifact_id: str
    mission_id: str | None = None
    artifact_type: str
    title: str
    stage: MissionStageCode | None = None
    lineage_id: str
    lineage_version: int = 1
    status: ArtifactLifecycleStatus
    produced_by: str
    created_at: datetime


class ArtifactLibraryResponse(StrictModel):
    mission_id: str
    items: tuple[ArtifactLibraryItemResponse, ...]


class ArtifactDetailResponse(StrictModel):
    artifact_id: str
    mission_id: str | None = None
    artifact_type: str
    title: str
    lineage_id: str
    lineage_version: int = 1
    current: bool = True
    produced_by: str
    created_at: datetime
    content_format: str = "json"
    content: Any


class ArtifactVersionItemResponse(StrictModel):
    artifact_id: str
    lineage_version: int = 1
    status: ArtifactLifecycleStatus
    created_at: datetime


class ArtifactVersionsResponse(StrictModel):
    artifact_id: str
    mission_id: str | None = None
    lineage_id: str
    versions: tuple[ArtifactVersionItemResponse, ...]


class ArtifactExportResponse(StrictModel):
    artifact_id: str
    mission_id: str | None = None
    format: str
    media_type: str
    content: str


class ArtifactDiffResponse(StrictModel):
    artifact_id: str
    mission_id: str | None = None
    lineage_id: str
    from_version: int
    to_version: int
    diff_format: str = "unified"
    diff: str
    summary: str


class ReviewSurfaceStatus(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    BLOCKED = "blocked"
    FAILED = "failed"


class ReviewItemResponse(StrictModel):
    review_id: str
    type: str
    status: ReviewSurfaceStatus
    title: str
    summary: str
    artifact_refs: tuple[str, ...] = ()


class MissionReviewsResponse(StrictModel):
    mission_id: str
    status: ReviewSurfaceStatus
    final_decision: str
    items: tuple[ReviewItemResponse, ...]


class StrategicVerificationSummaryResponse(StrictModel):
    all_task_contracts_satisfied: bool
    all_required_tests_present: bool
    all_required_docs_present: bool


class StrategicValidationSummaryResponse(StrictModel):
    matches_strategic_intent: bool
    matches_product_document: bool
    matches_architecture_document: bool
    mock_or_stub_detected: bool


class StrategicValidationResponse(StrictModel):
    mission_id: str
    status: ReviewSurfaceStatus
    final_decision: str
    verification_summary: StrategicVerificationSummaryResponse
    validation_summary: StrategicValidationSummaryResponse


__all__ = [
    "ArtifactDetailResponse",
    "ArtifactDiffResponse",
    "ArtifactExportResponse",
    "ArtifactLibraryItemResponse",
    "ArtifactLibraryResponse",
    "ArtifactLifecycleStatus",
    "ArtifactVersionItemResponse",
    "ArtifactVersionsResponse",
    "ApprovalChecklistItem",
    "ApprovalDetailResponse",
    "ApprovalListResponse",
    "ApprovalStatus",
    "ApprovalSummaryResponse",
    "ApprovalType",
    "ArtifactPayloadResponse",
    "GateDecisionRequest",
    "IntegrityStatus",
    "MissionCreateRequest",
    "MissionExecutionSummaryResponse",
    "MissionIntegrityResponse",
    "MissionListResponse",
    "MissionReviewsResponse",
    "MissionResponse",
    "MissionStageCode",
    "MissionStageItem",
    "MissionStagesResponse",
    "MissionStageStatus",
    "MissionTimelineResponse",
    "ProposalDecisionRequest",
    "PublicApiResponse",
    "ReviewItemResponse",
    "ReviewSurfaceStatus",
    "StrategicValidationResponse",
    "StrategicValidationSummaryResponse",
    "StrategicVerificationSummaryResponse",
    "ExecutionTaskStatus",
    "ExecutionTaskSummary",
    "WORKSPACE_RECOVERY_ACTIONS",
    "TaskInterventionRequest",
    "WorkspaceRecoveryRequest",
]
