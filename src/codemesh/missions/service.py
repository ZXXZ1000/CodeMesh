from __future__ import annotations

from uuid import uuid4

from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions.models import Mission, MissionPhase, MissionSnapshot, MissionStatus
from codemesh.shared import utc_now


class MissionTransitionError(RuntimeError):
    pass


class MissionService:
    def create_mission(self, raw_request: str) -> Mission:
        normalized_request = raw_request.strip()
        if not normalized_request:
            raise MissionTransitionError("raw_request must not be empty")

        return Mission(
            mission_id=f"mission-{uuid4().hex[:8]}",
            raw_request=normalized_request,
        )

    def attach_artifact(self, mission: Mission, artifact_id: str) -> Mission:
        if not artifact_id:
            raise MissionTransitionError("artifact_id must not be empty")

        artifact_ids = mission.artifact_ids
        if artifact_id not in artifact_ids:
            artifact_ids = (*artifact_ids, artifact_id)

        return mission.model_copy(
            update={
                "artifact_ids": artifact_ids,
                "updated_at": utc_now(),
            }
        )

    def open_gate(self, mission: Mission, gate: GateName) -> Mission:
        target_phase = {
            GateName.GATE_A: MissionPhase.GATE_A_PENDING,
            GateName.GATE_B: MissionPhase.GATE_B_PENDING,
            GateName.GATE_C: MissionPhase.GOVERNING,
        }[gate]
        return mission.model_copy(
            update={
                "phase": target_phase,
                "current_gate": gate,
                "updated_at": utc_now(),
            }
        )

    def start_deciding(self, mission: Mission) -> Mission:
        return self._transition(
            mission,
            allowed_phases={MissionPhase.UNDERSTANDING, MissionPhase.DECIDING},
            phase=MissionPhase.DECIDING,
        )

    def start_planning(self, mission: Mission) -> Mission:
        return self._transition(
            mission,
            allowed_phases={MissionPhase.GATE_B_PENDING, MissionPhase.PLANNING},
            phase=MissionPhase.PLANNING,
            clear_gate=True,
        )

    def start_execution(self, mission: Mission) -> Mission:
        return self._transition(
            mission,
            allowed_phases={
                MissionPhase.PLANNING,
                MissionPhase.EXECUTING,
                MissionPhase.GATE_B_PENDING,
            },
            phase=MissionPhase.EXECUTING,
            clear_gate=True,
        )

    def mark_delivery_ready(self, mission: Mission) -> Mission:
        return self.open_gate(mission, GateName.GATE_C)

    def close_governance(self, mission: Mission) -> Mission:
        return self._transition(
            mission,
            allowed_phases={MissionPhase.GOVERNING},
            phase=MissionPhase.COMPLETED,
            status=MissionStatus.COMPLETED,
            clear_gate=True,
        )

    def apply_gate_decision(self, mission: Mission, decision: GateDecision) -> Mission:
        if mission.current_gate != decision.gate:
            raise MissionTransitionError(
                f"mission is waiting on {mission.current_gate!r}, not {decision.gate!r}"
            )

        next_phase, next_status, clear_gate = self._resolve_gate_outcome(decision)
        return mission.model_copy(
            update={
                "phase": next_phase,
                "status": next_status,
                "current_gate": None if clear_gate else mission.current_gate,
                "gate_history": (*mission.gate_history, decision),
                "updated_at": utc_now(),
            }
        )

    def snapshot(self, mission: Mission) -> MissionSnapshot:
        return MissionSnapshot(
            mission_id=mission.mission_id,
            phase=mission.phase,
            status=mission.status,
            current_gate=mission.current_gate,
            artifact_ids=mission.artifact_ids,
            gate_history=mission.gate_history,
            created_at=mission.created_at,
            updated_at=mission.updated_at,
        )

    def _resolve_gate_outcome(
        self,
        decision: GateDecision,
    ) -> tuple[MissionPhase, MissionStatus, bool]:
        if decision.gate == GateName.GATE_A:
            if decision.action == GateAction.APPROVE:
                return MissionPhase.ARCHITECTING, MissionStatus.ACTIVE, True
            if decision.action == GateAction.REVISE:
                return MissionPhase.DECIDING, MissionStatus.ACTIVE, True
            return MissionPhase.REJECTED, MissionStatus.REJECTED, True

        if decision.gate == GateName.GATE_B:
            if decision.action == GateAction.APPROVE:
                return MissionPhase.PLANNING, MissionStatus.ACTIVE, True
            if decision.action == GateAction.REVISE:
                return MissionPhase.ARCHITECTING, MissionStatus.ACTIVE, True
            return MissionPhase.REJECTED, MissionStatus.REJECTED, True

        if decision.action == GateAction.REJECT:
            return MissionPhase.GOVERNING, MissionStatus.ACTIVE, True
        return MissionPhase.GOVERNING, MissionStatus.ACTIVE, True

    def _transition(
        self,
        mission: Mission,
        *,
        allowed_phases: set[MissionPhase],
        phase: MissionPhase,
        status: MissionStatus | None = None,
        clear_gate: bool = False,
    ) -> Mission:
        if mission.phase not in allowed_phases:
            raise MissionTransitionError(
                f"cannot transition mission from phase {mission.phase!r} to {phase!r}"
            )

        return mission.model_copy(
            update={
                "phase": phase,
                "status": status or mission.status,
                "current_gate": None if clear_gate else mission.current_gate,
                "updated_at": utc_now(),
            }
        )
