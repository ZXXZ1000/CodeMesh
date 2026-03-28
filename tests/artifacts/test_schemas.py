from __future__ import annotations

import pytest
from pydantic import ValidationError

from codemesh.artifacts import (  # noqa: E402
    ArtifactEnvelope,
    CodingProfile,
    ExecutionReportArtifact,
    MissionBriefArtifact,
    QAReportArtifact,
    TaskContractArtifact,
)


def test_mission_brief_requires_coding_profile() -> None:
    brief = MissionBriefArtifact(
        goal="build a backend service",
        constraints=["python 3.11+"],
        deliverables=["api"],
        acceptance_criteria=["tests pass"],
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    assert brief.artifact_type == "mission_brief"
    assert brief.coding_profile.runtime == "3.11"


def test_task_contract_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        TaskContractArtifact(
            task_id="T-1",
            title="bootstrap",
            goal="create project skeleton",
            scope_description="Create the first package skeleton.",
            unexpected="nope",
        )


def test_qa_report_supports_blocked_state() -> None:
    report = QAReportArtifact(
        task_id="T-1",
        status="blocked",
        summary="missing dependency",
        blocked_reason="external service unavailable",
    )

    assert report.status == "blocked"
    assert report.blocked_reason == "external service unavailable"


def test_execution_report_artifact_tracks_docs_and_risks() -> None:
    report = ExecutionReportArtifact(
        task_id="T-1",
        status="failed",
        summary="static checks failed",
        docs_updated=["src/codemesh/app/PROCESS.md"],
        unresolved_risks=["duplicate test basename still present"],
    )

    assert report.docs_updated == ["src/codemesh/app/PROCESS.md"]
    assert report.unresolved_risks == ["duplicate test basename still present"]


def test_artifact_envelope_wraps_typed_model() -> None:
    brief = MissionBriefArtifact(
        goal="build a backend service",
        coding_profile=CodingProfile(language="python", runtime="3.11"),
    )

    envelope = ArtifactEnvelope.from_model(
        "mission-1",
        brief,
        produced_by="strategist",
        consumed_by=["scout", "decider"],
        immutable_after="gate_a_approved",
    )

    assert envelope.artifact_id == "mission-1"
    assert envelope.artifact_type == "mission_brief"
    assert envelope.content["goal"] == "build a backend service"
    assert envelope.created_at.tzinfo is not None
