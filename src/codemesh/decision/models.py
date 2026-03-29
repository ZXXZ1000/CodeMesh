from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from codemesh.artifacts import CodingProfile
from codemesh.shared import StrictModel

NormalizedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ViewpointRole(StrEnum):
    STRATEGIST = "strategist"
    SCOUT = "scout"
    EXPLORER = "explorer"
    CRITIC = "critic"


class PromptContractRole(StrEnum):
    STRATEGIST = "strategist"
    SCOUT = "scout"
    EXPLORER = "explorer"
    CRITIC = "critic"
    DECIDER = "decider"


class MissionBrief(StrictModel):
    artifact_type: Literal["mission_brief"] = "mission_brief"
    version: int = 1
    goal: NormalizedText
    constraints: tuple[str, ...] = ()
    deliverables: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    coding_profile: CodingProfile

    @field_validator("constraints", "deliverables", "acceptance_criteria")
    @classmethod
    def _normalize_text_sequences(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class ViewpointCard(StrictModel):
    role: ViewpointRole
    summary: NormalizedText
    recommendation: NormalizedText
    evidence: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()

    @field_validator("evidence", "risks")
    @classmethod
    def _normalize_supporting_details(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class PromptOutputField(StrictModel):
    field: NormalizedText
    description: NormalizedText


class PromptContract(StrictModel):
    role: PromptContractRole
    objective: NormalizedText
    allowed_inputs: tuple[str, ...] = Field(min_length=1)
    forbidden_behaviors: tuple[str, ...] = Field(min_length=1)
    required_output_schema: tuple[PromptOutputField, ...] = Field(min_length=1)
    negative_example: tuple[str, ...] = Field(min_length=1)

    @field_validator("allowed_inputs", "forbidden_behaviors", "negative_example")
    @classmethod
    def _normalize_contract_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class OptionMemo(StrictModel):
    artifact_type: Literal["option_memo"] = "option_memo"
    version: int = 1
    recommended_option: NormalizedText
    rationale: NormalizedText
    risks: tuple[str, ...] = ()
    modules: tuple[str, ...] = ()
    rejected_options: tuple[str, ...] = ()

    @field_validator("risks", "modules", "rejected_options")
    @classmethod
    def _normalize_option_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(item.strip() for item in value if item.strip())


class DecisionBundle(StrictModel):
    mission_brief: MissionBrief
    cards: tuple[ViewpointCard, ...] = Field(min_length=1)
    option_memo: OptionMemo
