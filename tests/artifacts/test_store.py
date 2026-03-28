from __future__ import annotations

import pytest

from codemesh.artifacts import (  # noqa: E402
    ArtifactEnvelope,
    ArtifactLockedError,
    ArtifactNotFoundError,
    ArtifactStore,
)


def test_store_put_get_list_and_lock() -> None:
    store = ArtifactStore()
    envelope = ArtifactEnvelope(
        artifact_id="mission-1",
        artifact_type="generic",
        produced_by="strategist",
        content={"goal": "build a backend service"},
    )

    written = store.put(envelope)

    assert written.artifact.artifact_id == "mission-1"
    assert store.exists("mission-1") is True
    assert store.get("mission-1").artifact.content["goal"] == "build a backend service"
    assert len(store.list()) == 1

    locked = store.lock("mission-1")
    assert locked.locked is True


def test_store_can_filter_by_type() -> None:
    store = ArtifactStore()
    store.put(
        ArtifactEnvelope(
            artifact_id="brief-1",
            artifact_type="mission_brief",
            produced_by="strategist",
        )
    )
    store.put(
        ArtifactEnvelope(
            artifact_id="qa-1",
            artifact_type="qa_report",
            produced_by="qa",
        )
    )

    mission_briefs = store.list_by_type("mission_brief")

    assert [record.artifact.artifact_id for record in mission_briefs] == ["brief-1"]


def test_store_rejects_update_after_lock() -> None:
    store = ArtifactStore()
    store.put(
        ArtifactEnvelope(
            artifact_id="task-1",
            artifact_type="generic",
            produced_by="pm",
        )
    )
    store.lock("task-1")

    with pytest.raises(ArtifactLockedError):
        store.put(
            ArtifactEnvelope(
                artifact_id="task-1",
                artifact_type="generic",
                produced_by="pm",
                content={"updated": True},
            )
        )


def test_store_raises_for_missing_artifact() -> None:
    store = ArtifactStore()

    with pytest.raises(ArtifactNotFoundError):
        store.get("missing")
