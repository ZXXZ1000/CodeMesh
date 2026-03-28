from __future__ import annotations

from codemesh.gates import GateAction, GateName

MISSION_RESPONSE_BASELINE_FIELDS = (
    "mission_id",
    "status",
    "phase",
    "current_gate",
    "artifact_ids",
    "gate_history",
    "created_at",
    "updated_at",
)

MISSION_SNAPSHOT_BASELINE_FIELDS = (
    "mission_snapshot",
    "raw_request",
    "acceptance_summary",
    "governance_summary",
    "artifact_refs",
)

GATE_PACKET_BASELINE_FIELDS = (
    "mission_id",
    "gate",
    "status",
    "current_phase",
    "current_gate",
    "allowed_actions",
    "summary",
    "artifact_refs",
    "decision_history",
    "review_package",
)

TIMELINE_EVENT_BASELINE_FIELDS = (
    "mission_id",
    "event_id",
    "event_type",
    "payload",
    "created_at",
)

PATCH_PAYLOAD_BASELINE_FIELDS = (
    "task_id",
    "patch_path",
    "patch_empty",
    "patch_changed_files",
    "content",
)

GATE_ALLOWED_ACTIONS_BASELINE = {
    GateName.GATE_A: (GateAction.APPROVE, GateAction.REVISE, GateAction.REJECT),
    GateName.GATE_B: (GateAction.APPROVE, GateAction.REVISE, GateAction.REJECT),
    GateName.GATE_C: (GateAction.APPROVE, GateAction.REJECT),
}

SSE_SNAPSHOT_EVENT_TYPE = "mission:snapshot"
SSE_SNAPSHOT_REASON = "gap_too_large"

__all__ = [
    "GATE_ALLOWED_ACTIONS_BASELINE",
    "GATE_PACKET_BASELINE_FIELDS",
    "MISSION_RESPONSE_BASELINE_FIELDS",
    "MISSION_SNAPSHOT_BASELINE_FIELDS",
    "PATCH_PAYLOAD_BASELINE_FIELDS",
    "SSE_SNAPSHOT_EVENT_TYPE",
    "SSE_SNAPSHOT_REASON",
    "TIMELINE_EVENT_BASELINE_FIELDS",
]
