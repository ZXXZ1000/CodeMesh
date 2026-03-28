from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from codemesh.shared import StrictModel, utc_now


class ProposalType(StrEnum):
    RULE = "rule"
    SKILL = "skill"


class ProposalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class DecisionLogEntry(StrictModel):
    mission_id: str
    summary: str
    artifact_refs: tuple[str, ...] = ()
    created_at: object = Field(default_factory=utc_now)


class FailureRecord(StrictModel):
    source: str
    summary: str
    retry_directive: str | None = None
    unresolved_risks: tuple[str, ...] = ()
    artifact_refs: tuple[str, ...] = ()
    created_at: object = Field(default_factory=utc_now)


class GovernanceProposal(StrictModel):
    proposal_id: str
    artifact_type: Literal["skill_proposal"] = "skill_proposal"
    version: int = 1
    proposal_type: ProposalType
    title: str
    rationale: str
    recommendation: str
    source_failure_refs: tuple[str, ...] = ()
    status: ProposalStatus = ProposalStatus.PENDING
    decision_comments: str | None = None
    decided_by: str | None = None
    decided_at: datetime | None = None


class GovernanceSummary(StrictModel):
    decisions: tuple[DecisionLogEntry, ...] = ()
    failures: tuple[FailureRecord, ...] = ()
    proposals: tuple[GovernanceProposal, ...] = ()
