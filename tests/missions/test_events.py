from __future__ import annotations

import asyncio

from codemesh.missions import MissionEventStore


def test_event_store_subscription_receives_new_events() -> None:
    store = MissionEventStore()
    store.append(
        mission_id="mission-001",
        event_type="mission:created",
        payload={"requirement": "Build a user service"},
    )
    subscription = store.subscribe("mission-001")

    store.append(
        mission_id="mission-001",
        event_type="task:execution_completed",
        payload={"task_id": "T-1", "status": "succeeded"},
    )

    event = asyncio.run(subscription.receive(timeout=0.5))
    subscription.close()

    assert event.mission_id == "mission-001"
    assert event.event_id == 2
    assert event.event_type == "task:execution_completed"
    assert event.payload["_event_context"]["namespace"] == "codemesh.task.execution_completed"
    assert event.payload["_event_context"]["entity"] == "task"
    assert event.payload["_event_context"]["verb"] == "execution_completed"
    assert event.payload["_event_context"]["trace_id"] == (
        "mission-001:2:task:execution_completed"
    )
