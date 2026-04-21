from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from codemesh.planning import ArchitectureDocument
from codemesh.shared import StrictModel

NormalizedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _normalize_text_items(value: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(item.strip() for item in value if item.strip())


class ArchitectureRole(StrEnum):
    OPEN_SOURCE_LEVERAGE_ANALYST = "open_source_leverage_analyst"
    SYSTEM_ARCHITECT = "system_architect"
    DOMAIN_BOUNDARY_ARCHITECT = "domain_boundary_architect"
    DATA_API_ARCHITECT = "data_api_architect"
    RELIABILITY_SECURITY_ARCHITECT = "reliability_security_architect"
    DELIVERY_ARCHITECT = "delivery_architect"
    ARCHITECTURE_INTEGRATOR = "architecture_integrator"


class ArchitectureApprovalVerdict(StrEnum):
    APPROVE = "approve"
    REVISE = "revise"
    REJECT = "reject"


class ArchitecturePromptContract(StrictModel):
    role: ArchitectureRole
    objective: NormalizedText
    allowed_inputs: tuple[str, ...] = Field(min_length=1)
    forbidden_behaviors: tuple[str, ...] = Field(min_length=1)
    required_output_schema: tuple[str, ...] = Field(min_length=1)
    system_prompt_template: NormalizedText
    negative_example: tuple[str, ...] = Field(min_length=1)

    @field_validator(
        "allowed_inputs",
        "forbidden_behaviors",
        "required_output_schema",
        "negative_example",
    )
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class ArchitectureViewpointCard(StrictModel):
    role: ArchitectureRole
    summary: NormalizedText
    recommendation: NormalizedText
    evidence: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    approval_verdict: ArchitectureApprovalVerdict | None = None
    blocking_items: tuple[str, ...] = ()
    must_fix_before_freeze: tuple[str, ...] = ()
    response_markdown: str | None = None

    @field_validator("evidence", "risks", "blocking_items", "must_fix_before_freeze")
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class OssLeverageMemo(StrictModel):
    artifact_type: Literal["oss_leverage_memo"] = "oss_leverage_memo"
    version: int = 1
    decision: NormalizedText
    rationale: NormalizedText
    candidate_components: tuple[str, ...] = ()
    license_risks: tuple[str, ...] = ()
    maturity_risks: tuple[str, ...] = ()
    extensibility_notes: tuple[str, ...] = ()
    revision_comments: tuple[str, ...] = ()

    @field_validator(
        "candidate_components",
        "license_risks",
        "maturity_risks",
        "extensibility_notes",
        "revision_comments",
    )
    @classmethod
    def normalize_lists(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)


class ArchitectureBundle(StrictModel):
    artifact_type: Literal["architecture_bundle"] = "architecture_bundle"
    version: int = 1
    oss_leverage_memo: OssLeverageMemo
    architecture_document: ArchitectureDocument
    cards: tuple[ArchitectureViewpointCard, ...] = Field(min_length=1)
