from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from codemesh.shared import MutableStrictModel, StrictModel, utc_now

ArtifactType = Literal[
    "generic",
    "strategic_intent",
    "mission_brief",
    "goal_brief",
    "product_document",
    "architecture_document",
    "product_execution_mapping",
    "oss_leverage_memo",
    "option_memo",
    "task_tree",
    "task_contract",
    "execution_report",
    "qa_report",
    "repository_qa_report",
    "branch_acceptance_report",
    "module_delivery_bundle",
    "acceptance_note",
    "skill_proposal",
]


class CodingProfile(StrictModel):
    language: str
    runtime: str
    framework: str | None = None
    model_layer: str | None = None
    test_framework: str = "pytest"
    formatter: str = "ruff"
    linter: str = "ruff"
    type_checker: str = "mypy --strict"
    module_structure: str = "package_by_business"


class MissionBriefArtifact(StrictModel):
    artifact_type: Literal["mission_brief"] = "mission_brief"
    version: int = 1
    goal: str
    in_scope: list[str] = Field(default_factory=list)
    out_of_scope: list[str] = Field(default_factory=list)
    risk_boundaries: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    deliverables: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    coding_profile: CodingProfile


class TaskContractArtifact(StrictModel):
    artifact_type: Literal["task_contract"] = "task_contract"
    version: int = 1
    task_id: str
    title: str
    goal: str
    scope_description: str
    model_tier: str = "default"
    merge_strategy: str = "task_branch"
    owned_paths: list[str] = Field(default_factory=list)
    readable_paths: list[str] = Field(default_factory=list)
    forbidden_paths: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    docs: list[str] = Field(default_factory=list)
    acceptance: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)


class ExecutionReportArtifact(StrictModel):
    artifact_type: Literal["execution_report"] = "execution_report"
    version: int = 1
    task_id: str
    status: Literal["succeeded", "failed", "blocked"]
    summary: str
    changed_files: list[str] = Field(default_factory=list)
    tests_run: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    docs_updated: list[str] = Field(default_factory=list)
    unresolved_risks: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None


class QAReportArtifact(StrictModel):
    artifact_type: Literal["qa_report"] = "qa_report"
    version: int = 1
    task_id: str
    status: Literal["pass", "fail", "blocked"]
    checks: list[str] = Field(default_factory=list)
    summary: str
    evidence: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None


class ArtifactEnvelope(StrictModel):
    artifact_id: str
    artifact_type: ArtifactType = "generic"
    version: int = 1
    produced_by: str
    consumed_by: list[str] = Field(default_factory=list)
    immutable_after: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    content: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_model(
        cls,
        artifact_id: str,
        model: BaseModel,
        *,
        produced_by: str,
        consumed_by: list[str] | None = None,
        immutable_after: str | None = None,
    ) -> ArtifactEnvelope:
        artifact_type = cast(ArtifactType, getattr(model, "artifact_type", "generic"))
        version = getattr(model, "version", 1)
        return cls(
            artifact_id=artifact_id,
            artifact_type=artifact_type,
            version=version,
            produced_by=produced_by,
            consumed_by=list(consumed_by or []),
            immutable_after=immutable_after,
            content=model.model_dump(mode="python"),
        )


class ArtifactRecord(MutableStrictModel):
    artifact: ArtifactEnvelope
    locked: bool = False
