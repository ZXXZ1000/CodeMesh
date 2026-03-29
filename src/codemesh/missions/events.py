from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from queue import Empty, Queue
from typing import Any

from pydantic import Field

from codemesh.shared import StrictModel, utc_now


class MissionEvent(StrictModel):
    mission_id: str
    event_id: int
    event_type: str
    payload: dict[str, Any]
    created_at: datetime = Field(default_factory=utc_now)


class MissionEventSubscription:
    def __init__(
        self,
        *,
        mission_id: str,
        queue: Queue[MissionEvent],
        close_callback: Callable[[], None],
    ) -> None:
        self.mission_id = mission_id
        self._queue = queue
        self._close_callback = close_callback
        self._closed = False

    async def receive(self, *, timeout: float | None = None) -> MissionEvent:
        try:
            if timeout is None:
                return await asyncio.to_thread(self._queue.get)
            return await asyncio.to_thread(self._queue.get, True, timeout)
        except Empty as exc:
            raise TimeoutError from exc

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._close_callback()


class MissionEventStore:
    def __init__(self) -> None:
        self._events: dict[str, list[MissionEvent]] = {}
        self._subscribers: dict[str, list[Queue[MissionEvent]]] = {}

    def append(
        self,
        *,
        mission_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> MissionEvent:
        events = self._events.setdefault(mission_id, [])
        enriched_payload = _normalize_event_payload(
            mission_id=mission_id,
            event_id=len(events) + 1,
            event_type=event_type,
            payload=payload,
        )
        event = MissionEvent(
            mission_id=mission_id,
            event_id=len(events) + 1,
            event_type=event_type,
            payload=enriched_payload,
        )
        events.append(event)
        for subscriber in list(self._subscribers.get(mission_id, ())):
            subscriber.put_nowait(event.model_copy(deep=True))
        return event.model_copy(deep=True)

    def list_events(self, mission_id: str) -> tuple[MissionEvent, ...]:
        return tuple(event.model_copy(deep=True) for event in self._events.get(mission_id, ()))

    def list_after(self, mission_id: str, event_id: int) -> tuple[MissionEvent, ...]:
        return tuple(
            event.model_copy(deep=True)
            for event in self._events.get(mission_id, ())
            if event.event_id > event_id
        )

    def latest_event_id(self, mission_id: str) -> int | None:
        events = self._events.get(mission_id)
        if not events:
            return None
        return events[-1].event_id

    def subscribe(self, mission_id: str) -> MissionEventSubscription:
        subscriber: Queue[MissionEvent] = Queue()
        self._subscribers.setdefault(mission_id, []).append(subscriber)
        return MissionEventSubscription(
            mission_id=mission_id,
            queue=subscriber,
            close_callback=lambda: self.unsubscribe(mission_id, subscriber),
        )

    def unsubscribe(self, mission_id: str, subscriber: Queue[MissionEvent]) -> None:
        subscribers = self._subscribers.get(mission_id)
        if not subscribers:
            return
        self._subscribers[mission_id] = [
            candidate for candidate in subscribers if candidate is not subscriber
        ]
        if not self._subscribers[mission_id]:
            self._subscribers.pop(mission_id, None)

    def restore(self, mission_id: str, events: tuple[MissionEvent, ...]) -> None:
        ordered_events = sorted(events, key=lambda event: event.event_id)
        self._events[mission_id] = [event.model_copy(deep=True) for event in ordered_events]

    def clear_mission(self, mission_id: str) -> None:
        self._events.pop(mission_id, None)
        self._subscribers.pop(mission_id, None)


def _normalize_event_payload(
    *,
    mission_id: str,
    event_id: int,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    normalized = dict(payload)
    event_context = normalized.get("_event_context")
    if not isinstance(event_context, dict):
        event_context = {}
    entity, verb = _split_event_type(event_type)
    event_context.setdefault("namespace", f"codemesh.{entity}.{verb}")
    event_context.setdefault("entity", entity)
    event_context.setdefault("verb", verb)
    event_context.setdefault("trace_id", f"{mission_id}:{event_id}:{event_type}")
    normalized["_event_context"] = event_context
    return normalized


def _split_event_type(event_type: str) -> tuple[str, str]:
    if ":" not in event_type:
        return event_type, "updated"
    entity, verb = event_type.split(":", 1)
    return entity, verb
