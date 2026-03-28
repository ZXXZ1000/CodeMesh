from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from codemesh.gates import GateAction
from codemesh.shared import StrictModel


class MissionCreateRequest(StrictModel):
    requirement: str = Field(min_length=1)
    module: str | None = None
    modules: tuple[str, ...] | None = None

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


__all__ = [
    "ArtifactPayloadResponse",
    "GateDecisionRequest",
    "MissionCreateRequest",
    "MissionListResponse",
    "MissionResponse",
    "MissionTimelineResponse",
    "ProposalDecisionRequest",
    "PublicApiResponse",
]
