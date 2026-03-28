from __future__ import annotations

from hashlib import sha1

from codemesh.governance.models import (
    DecisionLogEntry,
    FailureRecord,
    GovernanceProposal,
    GovernanceSummary,
    ProposalStatus,
    ProposalType,
)
from codemesh.shared import utc_now


class GovernanceError(RuntimeError):
    pass


class GovernanceService:
    def record_decision(
        self,
        mission_id: str,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
    ) -> DecisionLogEntry:
        normalized_summary = summary.strip()
        if not normalized_summary:
            raise GovernanceError("decision summary must not be empty")
        return DecisionLogEntry(
            mission_id=mission_id,
            summary=normalized_summary,
            artifact_refs=artifact_refs,
        )

    def record_failure(
        self,
        source: str,
        summary: str,
        *,
        retry_directive: str | None = None,
        unresolved_risks: tuple[str, ...] = (),
        artifact_refs: tuple[str, ...] = (),
    ) -> FailureRecord:
        normalized_summary = summary.strip()
        if not normalized_summary:
            raise GovernanceError("failure summary must not be empty")
        return FailureRecord(
            source=source,
            summary=normalized_summary,
            retry_directive=retry_directive,
            unresolved_risks=unresolved_risks,
            artifact_refs=artifact_refs,
        )

    def build_proposal_from_failures(
        self,
        failures: tuple[FailureRecord, ...],
    ) -> GovernanceProposal | None:
        risks = tuple(
            risk
            for failure in failures
            for risk in failure.unresolved_risks
        )
        if not risks:
            return None
        deduplicated_risks = tuple(sorted(set(risks)))
        failure_refs = tuple(failure.source for failure in failures)

        return GovernanceProposal(
            proposal_id=self._build_proposal_id(
                failure_refs=failure_refs,
                risks=deduplicated_risks,
            ),
            proposal_type=ProposalType.RULE,
            title="Stabilize recurring execution failures",
            rationale=(
                "Repeated unresolved risks indicate the current contract "
                "or QA rules are not hard enough."
            ),
            recommendation=(
                "Promote these recurring risks into rules: "
                f"{', '.join(deduplicated_risks)}"
            ),
            source_failure_refs=failure_refs,
        )

    def decide_proposal(
        self,
        proposal: GovernanceProposal,
        *,
        action: object,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> GovernanceProposal:
        action_value = getattr(action, "value", action)
        if action_value not in {"approve", "reject"}:
            raise GovernanceError("proposal decisions only support approve or reject")
        if proposal.status != ProposalStatus.PENDING:
            raise GovernanceError(f"proposal {proposal.proposal_id!r} is already decided")

        next_status = (
            ProposalStatus.APPROVED
            if action_value == "approve"
            else ProposalStatus.REJECTED
        )
        return proposal.model_copy(
            update={
                "status": next_status,
                "decision_comments": comments,
                "decided_by": decided_by,
                "decided_at": utc_now(),
            }
        )

    def summarize(
        self,
        *,
        decisions: tuple[DecisionLogEntry, ...] = (),
        failures: tuple[FailureRecord, ...] = (),
    ) -> GovernanceSummary:
        proposal = self.build_proposal_from_failures(failures)
        proposals = (proposal,) if proposal is not None else ()
        return GovernanceSummary(
            decisions=decisions,
            failures=failures,
            proposals=proposals,
        )

    def _build_proposal_id(
        self,
        *,
        failure_refs: tuple[str, ...],
        risks: tuple[str, ...],
    ) -> str:
        payload = "\n".join((*failure_refs, *risks))
        digest = sha1(payload.encode("utf-8")).hexdigest()[:8]
        return f"proposal-{digest}"
