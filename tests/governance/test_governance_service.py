from __future__ import annotations

from codemesh.gates import GateAction
from codemesh.governance import GovernanceService, ProposalStatus


def test_governance_service_builds_proposal_from_failures() -> None:
    service = GovernanceService()
    failures = (
        service.record_failure(
            source="execution:T-1",
            summary="duplicate test basenames",
            retry_directive="retry",
            unresolved_risks=("duplicate test basenames",),
            artifact_refs=("mission-1:execution_report:T-1", "mission-1:qa_report:T-1"),
        ),
    )

    summary = service.summarize(decisions=(), failures=failures)

    assert len(summary.proposals) == 1
    assert summary.proposals[0].proposal_id.startswith("proposal-")
    assert "duplicate test basenames" in summary.proposals[0].recommendation


def test_governance_service_summarize_preserves_inputs_and_deduplicates_risks() -> None:
    service = GovernanceService()
    decision = service.record_decision(
        mission_id="mission-1",
        summary="promote repeated QA failures into governance review",
        artifact_refs=("option_memo:mission-1",),
    )
    failures = (
        service.record_failure(
            source="execution:T-1",
            summary="duplicate test basenames",
            retry_directive="retry",
            unresolved_risks=("duplicate test basenames", "flaky qa verdict"),
            artifact_refs=("mission-1:execution_report:T-1",),
        ),
        service.record_failure(
            source="qa:T-1",
            summary="qa retry still unstable",
            retry_directive="escalate",
            unresolved_risks=("duplicate test basenames",),
            artifact_refs=("mission-1:qa_report:T-1",),
        ),
    )

    summary = service.summarize(decisions=(decision,), failures=failures)

    assert summary.decisions == (decision,)
    assert summary.failures == failures
    assert len(summary.proposals) == 1
    assert summary.proposals[0].source_failure_refs == ("execution:T-1", "qa:T-1")
    assert summary.proposals[0].recommendation.endswith(
        "duplicate test basenames, flaky qa verdict"
    )
    assert summary.failures[0].artifact_refs == ("mission-1:execution_report:T-1",)


def test_governance_service_skips_proposal_when_failures_have_no_unresolved_risks() -> None:
    service = GovernanceService()
    failures = (
        service.record_failure(
            source="execution:T-1",
            summary="transient network timeout",
            retry_directive="retry",
            artifact_refs=("mission-1:execution_report:T-1",),
        ),
    )

    summary = service.summarize(decisions=(), failures=failures)

    assert summary.failures == failures
    assert summary.proposals == ()


def test_governance_service_records_decisions() -> None:
    service = GovernanceService()
    decision = service.record_decision(
        mission_id="mission-1",
        summary="bootstrap first",
        artifact_refs=("option_memo:mission-1",),
    )

    assert decision.summary == "bootstrap first"
    assert decision.artifact_refs == ("option_memo:mission-1",)


def test_governance_service_decides_proposal() -> None:
    service = GovernanceService()
    failures = (
        service.record_failure(
            source="execution:T-1",
            summary="duplicate test basenames",
            retry_directive="retry",
            unresolved_risks=("duplicate test basenames",),
            artifact_refs=("mission-1:execution_report:T-1",),
        ),
    )
    proposal = service.summarize(decisions=(), failures=failures).proposals[0]

    decided = service.decide_proposal(
        proposal,
        action=GateAction.APPROVE,
        comments="promote into the baseline rules",
    )

    assert decided.status == ProposalStatus.APPROVED
    assert decided.decision_comments == "promote into the baseline rules"
    assert decided.decided_by == "human_founder"
    assert decided.decided_at is not None


def test_governance_service_generates_stable_content_based_proposal_ids() -> None:
    service = GovernanceService()
    failures = (
        service.record_failure(
            source="execution:T-1",
            summary="duplicate test basenames",
            retry_directive="retry",
            unresolved_risks=("duplicate test basenames",),
        ),
        service.record_failure(
            source="qa:T-1",
            summary="qa retry still unstable",
            retry_directive="escalate",
            unresolved_risks=("flaky qa verdict",),
        ),
    )

    first = service.summarize(decisions=(), failures=failures).proposals[0]
    second = service.summarize(decisions=(), failures=failures).proposals[0]
    changed = service.summarize(
        decisions=(),
        failures=(
            *failures,
            service.record_failure(
                source="execution:T-2",
                summary="new drift",
                retry_directive="abort",
                unresolved_risks=("workspace merge conflict",),
            ),
        ),
    ).proposals[0]

    assert first.proposal_id == second.proposal_id
    assert changed.proposal_id != first.proposal_id
