from __future__ import annotations

from fastapi.testclient import TestClient

from codemesh.api import (
    GATE_ALLOWED_ACTIONS_BASELINE,
    GATE_PACKET_BASELINE_FIELDS,
    MISSION_RESPONSE_BASELINE_FIELDS,
    MISSION_SNAPSHOT_BASELINE_FIELDS,
    PATCH_PAYLOAD_BASELINE_FIELDS,
    SSE_SNAPSHOT_EVENT_TYPE,
    SSE_SNAPSHOT_REASON,
    TIMELINE_EVENT_BASELINE_FIELDS,
    MissionResponse,
    create_app,
)
from codemesh.api.app import _build_sse_messages
from codemesh.app import build_runtime
from codemesh.gates import GateName, GateService


def test_mission_response_schema_preserves_baseline_fields() -> None:
    model_fields = tuple(MissionResponse.model_fields)

    for field in MISSION_RESPONSE_BASELINE_FIELDS:
        assert field in model_fields


def test_gate_service_allowed_actions_preserve_baseline() -> None:
    service = GateService()

    for gate_name, expected_actions in GATE_ALLOWED_ACTIONS_BASELINE.items():
        assert service.allowed_actions(gate_name) == expected_actions


def test_snapshot_timeline_and_gate_packet_endpoints_preserve_baseline_contract() -> None:
    client = TestClient(create_app())
    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]

    snapshot_payload = client.get(
        f"/api/v1/missions/{mission_id}/snapshot"
    ).json()["payload"]
    gate_packet_payload = client.get(
        f"/api/v1/missions/{mission_id}/gates/gate_a"
    ).json()["payload"]
    timeline_payload = client.get(f"/api/v1/missions/{mission_id}/timeline").json()["events"]

    for field in MISSION_SNAPSHOT_BASELINE_FIELDS:
        assert field in snapshot_payload
    for field in MISSION_RESPONSE_BASELINE_FIELDS:
        assert field in snapshot_payload["mission_snapshot"]
    for field in GATE_PACKET_BASELINE_FIELDS:
        assert field in gate_packet_payload
    for field in TIMELINE_EVENT_BASELINE_FIELDS:
        assert field in timeline_payload[0]

    assert tuple(gate_packet_payload["allowed_actions"]) == tuple(
        action.value for action in GATE_ALLOWED_ACTIONS_BASELINE[GateName.GATE_A]
    )


def test_events_snapshot_fallback_preserves_frozen_event_type_and_reason() -> None:
    runtime = build_runtime()
    record = runtime.mission_control_service.create_mission("Build a user service")
    mission_id = record.mission_snapshot.mission_id
    payload = _build_sse_messages(
        service=runtime.mission_control_service,
        mission_id=mission_id,
        timeline=runtime.mission_control_service.get_timeline(mission_id),
        last_event_id="999",
    )[0]

    assert f"event: {SSE_SNAPSHOT_EVENT_TYPE}" in payload
    assert SSE_SNAPSHOT_REASON in payload


def test_patch_endpoint_preserves_baseline_contract(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    runtime = build_runtime(
        project_root=project_root,
        state_root=tmp_path / ".codemesh",
    )
    client = TestClient(create_app(runtime=runtime))
    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]
    gate_a_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={"action": "approve"},
    )
    assert gate_a_response.status_code == 200
    gate_b_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_b/decision",
        json={"action": "approve"},
    )
    assert gate_b_response.status_code == 200
    execution_reports = client.get(
        f"/api/v1/missions/{mission_id}/execution-reports"
    ).json()["payload"]
    assert execution_reports
    task_id = execution_reports[0]["task_id"]

    patch_payload = client.get(f"/api/v1/missions/{mission_id}/patches/{task_id}").json()["payload"]

    for field in PATCH_PAYLOAD_BASELINE_FIELDS:
        assert field in patch_payload
