from __future__ import annotations

import json
import shutil
from pathlib import Path

from codemesh.artifacts import ArtifactRecord
from codemesh.missions.events import MissionEvent
from codemesh.missions.models import Mission, MissionRecord
from codemesh.observability import OperationRecord
from codemesh.shared import StrictModel


class PersistedMissionState(StrictModel):
    mission: Mission
    record: MissionRecord
    events: tuple[MissionEvent, ...] = ()
    operations: tuple[OperationRecord, ...] = ()
    artifacts: tuple[ArtifactRecord, ...] = ()


class MissionStateRepositoryError(RuntimeError):
    pass


class MissionStateRepository:
    def __init__(self, root_dir: str | Path) -> None:
        self._root_dir = Path(root_dir)
        self._missions_dir = self._root_dir / "missions"

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    def mission_dir(self, mission_id: str) -> Path:
        return self._missions_dir / mission_id

    def mission_state_path(self, mission_id: str) -> Path:
        return self.mission_dir(mission_id) / "state.json"

    def mission_operations_path(self, mission_id: str) -> Path:
        return self.mission_dir(mission_id) / "operations.jsonl"

    def mission_patch_dir(self, mission_id: str) -> Path:
        return self._root_dir / "patches" / mission_id

    def save(self, state: PersistedMissionState) -> Path:
        mission_dir = self.mission_dir(state.mission.mission_id)
        mission_dir.mkdir(parents=True, exist_ok=True)
        state_path = self.mission_state_path(state.mission.mission_id)
        state_path.write_text(
            json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return state_path

    def load_all(self) -> tuple[PersistedMissionState, ...]:
        if not self._missions_dir.exists():
            return ()

        states: list[PersistedMissionState] = []
        for state_path in sorted(self._missions_dir.glob("*/state.json")):
            try:
                payload = json.loads(state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise MissionStateRepositoryError(
                    f"persisted mission state at {state_path} is not valid JSON"
                ) from exc
            states.append(PersistedMissionState.model_validate(payload))
        return tuple(states)

    def delete(self, mission_id: str) -> None:
        mission_dir = self.mission_dir(mission_id)
        if mission_dir.exists():
            shutil.rmtree(mission_dir)


__all__ = [
    "MissionStateRepository",
    "MissionStateRepositoryError",
    "PersistedMissionState",
]
