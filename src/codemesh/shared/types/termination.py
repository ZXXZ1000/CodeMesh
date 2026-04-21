from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from codemesh.shared.types.base import StrictModel


def _normalize_text_items(value: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(item.strip() for item in value if item.strip()))


class TerminationKind(StrEnum):
    COMPLETED = "completed"
    REVIEW_COMPLETED = "review_completed"


class TerminationSignal(StrictModel):
    name: str
    kind: TerminationKind
    status: str
    source_ref: str
    evidence_ref: str
    description: str


class TerminationObservation(StrictModel):
    surface: str
    direct_fact: str
    supported_kinds: tuple[TerminationKind, ...] = Field(min_length=1)
    source_ref: str
    evidence_ref: str

    @field_validator("supported_kinds")
    @classmethod
    def normalize_supported_kinds(
        cls,
        value: tuple[TerminationKind, ...],
    ) -> tuple[TerminationKind, ...]:
        return tuple(dict.fromkeys(value))


class TerminationContract(StrictModel):
    artifact_type: Literal["termination_contract"] = "termination_contract"
    contract_name: Literal["unified_termination_contract"] = "unified_termination_contract"
    version: int = 1
    summary: str
    kind_relationship: str
    canonical_fields: tuple[str, ...] = Field(min_length=1)
    terminal_kinds: tuple[TerminationKind, ...] = Field(min_length=1)
    signals: tuple[TerminationSignal, ...] = Field(min_length=1)
    observations: tuple[TerminationObservation, ...] = Field(min_length=1)
    polling_policy: str
    evidence_policy: str

    @field_validator("canonical_fields")
    @classmethod
    def normalize_canonical_fields(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_text_items(value)

    @field_validator("terminal_kinds")
    @classmethod
    def normalize_terminal_kinds(
        cls,
        value: tuple[TerminationKind, ...],
    ) -> tuple[TerminationKind, ...]:
        return tuple(dict.fromkeys(value))

    @model_validator(mode="after")
    def validate_contract(self) -> TerminationContract:
        signal_names: set[str] = set()
        signal_kinds: set[TerminationKind] = set()
        for signal in self.signals:
            if signal.name in signal_names:
                raise ValueError("termination contract cannot repeat signal names")
            signal_names.add(signal.name)
            signal_kinds.add(signal.kind)
        if tuple(dict.fromkeys(self.terminal_kinds)) != self.terminal_kinds:
            raise ValueError("termination contract terminal_kinds must stay unique")
        missing_signal_kinds = set(self.terminal_kinds) - signal_kinds
        if missing_signal_kinds:
            raise ValueError(
                "termination contract terminal_kinds must be backed by signals"
            )
        for observation in self.observations:
            unknown_kinds = set(observation.supported_kinds) - set(self.terminal_kinds)
            if unknown_kinds:
                raise ValueError(
                    "termination contract observations cannot reference unknown kinds"
                )
        return self
