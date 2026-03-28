from __future__ import annotations

import builtins
from typing import Any

from .schemas import ArtifactEnvelope, ArtifactRecord, ArtifactType


class ArtifactStoreError(RuntimeError):
    pass


class ArtifactNotFoundError(ArtifactStoreError):
    pass


class ArtifactLockedError(ArtifactStoreError):
    pass


class ArtifactStore:
    def __init__(self) -> None:
        self._records: dict[str, ArtifactRecord] = {}

    def put(self, artifact: ArtifactEnvelope) -> ArtifactRecord:
        existing = self._records.get(artifact.artifact_id)
        if existing is not None and existing.locked:
            raise ArtifactLockedError(f"artifact {artifact.artifact_id!r} is locked")

        record = ArtifactRecord(artifact=artifact.model_copy(deep=True), locked=False)
        self._records[artifact.artifact_id] = record
        return record.model_copy(deep=True)

    def get(self, artifact_id: str) -> ArtifactRecord:
        record = self._records.get(artifact_id)
        if record is None:
            raise ArtifactNotFoundError(f"artifact {artifact_id!r} not found")
        return record.model_copy(deep=True)

    def list(self) -> builtins.list[ArtifactRecord]:
        return [record.model_copy(deep=True) for record in self._records.values()]

    def list_by_type(self, artifact_type: ArtifactType) -> builtins.list[ArtifactRecord]:
        return [
            record.model_copy(deep=True)
            for record in self._records.values()
            if record.artifact.artifact_type == artifact_type
        ]

    def lock(self, artifact_id: str) -> ArtifactRecord:
        record = self._records.get(artifact_id)
        if record is None:
            raise ArtifactNotFoundError(f"artifact {artifact_id!r} not found")

        record.locked = True
        return record.model_copy(deep=True)

    def exists(self, artifact_id: str) -> bool:
        return artifact_id in self._records

    def snapshot(self) -> dict[str, ArtifactRecord]:
        return {
            artifact_id: record.model_copy(deep=True)
            for artifact_id, record in self._records.items()
        }

    def dump(self) -> dict[str, dict[str, Any]]:
        return {
            artifact_id: record.model_dump(mode="python")
            for artifact_id, record in self._records.items()
        }
