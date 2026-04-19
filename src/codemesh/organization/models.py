from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from codemesh.shared import StrictModel

NormalizedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _normalize_text_items(value: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(item.strip() for item in value if item.strip())


class RuntimeStatus(StrEnum):
    PLANNED = "planned"
    PARTIAL = "partial"
    IMPLEMENTED = "implemented"


class ReviewMode(StrEnum):
    NONE = "none"
    HUMAN_APPROVAL = "human_approval"
    MACHINE_REVIEW = "machine_review"


class OperatingModelComponent(StrictModel):
    name: NormalizedText
    method: NormalizedText
    purpose: NormalizedText


class DaciContract(StrictModel):
    driver: NormalizedText
    approver: NormalizedText
    contributors: tuple[str, ...] = ()
    informed: tuple[str, ...] = ()

    @field_validator("contributors", "informed")
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class OrganizationRole(StrictModel):
    role_id: NormalizedText
    layer_id: NormalizedText
    name: NormalizedText
    objective: NormalizedText
    optimization_target: NormalizedText
    primary_artifact: NormalizedText
    allowed_inputs: tuple[str, ...] = Field(min_length=1)
    outputs: tuple[str, ...] = Field(min_length=1)
    forbidden_behaviors: tuple[str, ...] = Field(min_length=1)
    review_targets: tuple[str, ...] = ()
    system_prompt_template: NormalizedText
    runtime_status: RuntimeStatus = RuntimeStatus.PLANNED
    runtime_binding: tuple[str, ...] = ()

    @field_validator(
        "allowed_inputs",
        "outputs",
        "forbidden_behaviors",
        "review_targets",
        "runtime_binding",
    )
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class OrganizationLayer(StrictModel):
    layer_id: NormalizedText
    stage_family: Literal["sponsor", "strategic", "operational", "tactical"]
    name: NormalizedText
    objective: NormalizedText
    focus: tuple[str, ...] = Field(min_length=1)
    outputs: tuple[str, ...] = Field(min_length=1)
    prohibited_scope: tuple[str, ...] = Field(min_length=1)
    review_mode: ReviewMode = ReviewMode.NONE
    approval_artifact: str | None = None
    roles: tuple[OrganizationRole, ...] = Field(min_length=1)
    daci: DaciContract
    runtime_status: RuntimeStatus = RuntimeStatus.PLANNED
    runtime_notes: tuple[str, ...] = ()

    @field_validator("focus", "outputs", "prohibited_scope", "runtime_notes")
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class OrganizationBlueprint(StrictModel):
    artifact_type: Literal["organization_blueprint"] = "organization_blueprint"
    version: int = 1
    identity: NormalizedText
    charter: NormalizedText
    operating_models: tuple[OperatingModelComponent, ...] = Field(min_length=1)
    engineering_principles: tuple[str, ...] = Field(min_length=1)
    language_selection_ladder: tuple[str, ...] = Field(min_length=1)
    layers: tuple[OrganizationLayer, ...] = Field(min_length=1)
    attention_rules: tuple[str, ...] = Field(min_length=1)
    human_approval_artifacts: tuple[str, ...] = Field(min_length=1)
    machine_review_artifacts: tuple[str, ...] = Field(min_length=1)
    review_chain: tuple[str, ...] = Field(min_length=1)
    exit_criteria: tuple[str, ...] = Field(min_length=1)
    current_gaps: tuple[str, ...] = ()

    @field_validator(
        "engineering_principles",
        "language_selection_ladder",
        "attention_rules",
        "human_approval_artifacts",
        "machine_review_artifacts",
        "review_chain",
        "exit_criteria",
        "current_gaps",
    )
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)
