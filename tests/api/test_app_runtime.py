from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from codemesh.api import create_app
from codemesh.api.app import (
    _build_sse_messages,
    _stream_observation_messages,
    _stream_sse_messages,
)
from tests.api.test_app import FakeMissionService, FakeRuntime


def test_build_sse_messages_supports_replay_and_snapshot_fallback() -> None:
    service = FakeMissionService()
    timeline = service.get_timeline("mission-001")

    replay_messages = _build_sse_messages(
        service=service,
        mission_id="mission-001",
        timeline=timeline,
        last_event_id="1",
    )
    snapshot_messages = _build_sse_messages(
        service=service,
        mission_id="mission-001",
        timeline=timeline,
        last_event_id="999",
    )

    assert "event: gate:pending" in replay_messages[0]
    assert "event: mission:snapshot" in snapshot_messages[0]


def test_stream_sse_messages_emits_live_events_after_replay() -> None:
    service = FakeMissionService()

    class FakeStreamingRequest:
        async def is_disconnected(self) -> bool:
            return False

    async def collect() -> str:
        stream = _stream_sse_messages(
            service=service,
            mission_id="mission-001",
            request=FakeStreamingRequest(),
            last_event_id="2",
        )

        async def publish() -> None:
            await asyncio.sleep(0.05)
            service._append_event(
                "mission-001",
                "task:execution_completed",
                {"task_id": "T-1", "status": "succeeded"},
            )

        publisher = asyncio.create_task(publish())
        message = await stream.__anext__()
        await publisher
        await stream.aclose()
        return message

    payload = asyncio.run(collect())

    assert "event: task:execution_completed" in payload


def test_stream_observation_messages_emits_snapshot_and_live_update() -> None:
    service = FakeMissionService()

    class FakeStreamingRequest:
        async def is_disconnected(self) -> bool:
            return False

    async def collect() -> tuple[str, str]:
        stream = _stream_observation_messages(
            service=service,
            mission_id="mission-001",
            request=FakeStreamingRequest(),
            surface="execution",
        )
        first = await stream.__anext__()

        async def publish() -> None:
            await asyncio.sleep(0.05)
            service._append_event(
                "mission-001",
                "task:execution_completed",
                {"task_id": "T-1", "status": "succeeded"},
            )

        publisher = asyncio.create_task(publish())
        second = await stream.__anext__()
        await publisher
        await stream.aclose()
        return first, second

    snapshot_payload, live_payload = asyncio.run(collect())

    assert "event: observation:execution" in snapshot_payload
    assert '"surface": "execution"' in snapshot_payload
    assert "event: observation:execution" in live_payload
    assert '"source_event_type": "task:execution_completed"' in live_payload


def test_gate_decision_endpoint_advances_mission() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))
    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]

    gate_a_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={"action": "approve"},
    )
    gate_b_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_b/decision",
        json={"action": "approve"},
    )

    assert gate_a_response.status_code == 200
    assert gate_a_response.json()["phase"] == "gate_b_pending"
    assert gate_a_response.json()["current_gate"] == "gate_b"
    assert gate_b_response.status_code == 200
    assert gate_b_response.json()["phase"] == "completed"
    assert gate_b_response.json()["status"] == "completed"


def test_mission_not_found_returns_404() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-missing")

    assert response.status_code == 404


def test_default_app_wires_runtime_mission_control_service() -> None:
    client = TestClient(create_app())

    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    assert create_response.status_code == 201

    mission_id = create_response.json()["mission_id"]
    assert create_response.json()["phase"] == "gate_a_pending"

    response = client.get(f"/api/v1/missions/{mission_id}/brief")

    assert response.status_code == 200
    assert response.json()["payload"]["artifact_type"] == "mission_brief"

    gate_a_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={"action": "approve"},
    )
    assert gate_a_response.status_code == 200
    assert gate_a_response.json()["phase"] == "gate_b_pending"

    gate_b_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_b/decision",
        json={"action": "approve"},
    )
    assert gate_b_response.status_code == 200
    assert gate_b_response.json()["phase"] in {"executing", "governing", "completed"}

    task_tree_response = client.get(f"/api/v1/missions/{mission_id}/task-tree")

    assert task_tree_response.status_code == 200
    assert len(task_tree_response.json()["payload"]["nodes"]) >= 1


def test_default_app_gate_a_revise_rebuilds_decision_bundle() -> None:
    client = TestClient(create_app())

    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]

    revise_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={
            "action": "revise",
            "comments": "Add governance policy review and execution workspace tracing.",
        },
    )
    memo_response = client.get(f"/api/v1/missions/{mission_id}/option-memo")

    assert revise_response.status_code == 200
    assert revise_response.json()["phase"] == "gate_a_pending"
    assert revise_response.json()["current_gate"] == "gate_a"
    assert memo_response.status_code == 200
    assert memo_response.json()["payload"]["modules"] == ["app", "api", "execution", "governance"]


def test_runtime_without_mission_control_service_returns_503() -> None:
    client = TestClient(create_app(runtime=FakeRuntime()))

    response = client.get("/api/v1/missions")

    assert response.status_code == 503
    assert "mission_control_service" in response.json()["detail"]
