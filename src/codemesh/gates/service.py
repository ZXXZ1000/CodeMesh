from __future__ import annotations

from codemesh.gates.models import (
    GateAction,
    GateAReviewPackage,
    GateBReviewPackage,
    GateCReviewPackage,
    GateDecision,
    GateName,
    GatePacket,
    GateSnapshot,
    GateStatus,
)


class GateService:
    """Small service wrapper for gate lifecycle transitions."""

    def open_gate(self, gate: GateSnapshot) -> GateSnapshot:
        return gate.model_copy(update={"status": GateStatus.WAITING})

    def decide(self, gate: GateSnapshot, decision: GateDecision) -> GateSnapshot:
        if gate.gate != decision.gate:
            raise ValueError(
                f"gate decision {decision.gate!r} does not match current gate {gate.gate!r}"
            )
        return gate.model_copy(
            update={
                "status": GateStatus.DECIDED,
                "last_decision": decision,
            }
        )

    def snapshot_for_mission(
        self,
        *,
        gate: GateName,
        current_gate: GateName | None,
        gate_history: tuple[GateDecision, ...],
    ) -> GateSnapshot:
        last_decision = next((item for item in reversed(gate_history) if item.gate == gate), None)
        if current_gate == gate:
            status = GateStatus.WAITING
        elif last_decision is not None:
            status = GateStatus.DECIDED
        else:
            status = GateStatus.IDLE
        return GateSnapshot(gate=gate, status=status, last_decision=last_decision)

    def allowed_actions(self, gate: GateName) -> tuple[GateAction, ...]:
        if gate == GateName.GATE_C:
            return (GateAction.APPROVE, GateAction.REJECT)
        return (GateAction.APPROVE, GateAction.REVISE, GateAction.REJECT)

    def build_packet(
        self,
        *,
        mission_id: str,
        current_phase: str,
        current_gate: GateName | None,
        gate_snapshot: GateSnapshot,
        summary: str,
        artifact_refs: dict[str, object],
        decision_history: tuple[GateDecision, ...],
        review_package: GateAReviewPackage | GateBReviewPackage | GateCReviewPackage,
    ) -> GatePacket:
        return GatePacket(
            mission_id=mission_id,
            gate=gate_snapshot.gate,
            status=gate_snapshot.status,
            current_phase=current_phase,
            current_gate=current_gate,
            allowed_actions=self.allowed_actions(gate_snapshot.gate),
            summary=summary,
            artifact_refs=artifact_refs,
            decision_history=decision_history,
            review_package=review_package,
            last_decision=gate_snapshot.last_decision,
        )
