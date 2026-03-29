from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from codemesh.observability.models import OperationRecord

OperationAttributeScalar = str | bool | int | float
OperationAttributeValue = OperationAttributeScalar | tuple[OperationAttributeScalar, ...]


class OperationRecordExporter(ABC):
    @abstractmethod
    def export(self, record: OperationRecord) -> None:
        """Persist one operation record without mutating store state."""


@dataclass(frozen=True, slots=True)
class OperationExportPayload:
    event_name: str
    attributes: dict[str, OperationAttributeValue]
    record: OperationRecord


class JsonlOperationExporter(OperationRecordExporter):
    def __init__(self, root_dir: str | Path) -> None:
        self._root_dir = Path(root_dir)

    def export(self, record: OperationRecord) -> None:
        export_path = self.export_path(record.mission_id)
        export_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record.model_dump(mode="json"), ensure_ascii=False)
        with export_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{payload}\n")

    def export_path(self, mission_id: str) -> Path:
        return self._root_dir / mission_id / "operations.jsonl"


class CompositeOperationExporter(OperationRecordExporter):
    def __init__(self, exporters: Sequence[OperationRecordExporter]) -> None:
        self._exporters = tuple(exporters)

    def export(self, record: OperationRecord) -> None:
        for exporter in self._exporters:
            try:
                exporter.export(record.model_copy(deep=True))
            except Exception:
                continue


class CallbackOperationExporter(OperationRecordExporter):
    def __init__(self, callback: Callable[[OperationExportPayload], None]) -> None:
        self._callback = callback

    def export(self, record: OperationRecord) -> None:
        self._callback(build_operation_export_payload(record))


class OTelLikeOperationExporter(OperationRecordExporter):
    def __init__(
        self,
        callback: Callable[[str, dict[str, OperationAttributeValue]], None],
    ) -> None:
        self._callback = callback

    def export(self, record: OperationRecord) -> None:
        payload = build_operation_export_payload(record)
        self._callback(payload.event_name, dict(payload.attributes))


def build_operation_export_payload(record: OperationRecord) -> OperationExportPayload:
    return OperationExportPayload(
        event_name=record.event,
        attributes=build_operation_attributes(record),
        record=record.model_copy(deep=True),
    )


def build_operation_attributes(record: OperationRecord) -> dict[str, OperationAttributeValue]:
    attributes: dict[str, OperationAttributeValue] = {
        "codemesh.event": record.event,
        "codemesh.mission.id": record.mission_id,
        "codemesh.operation.id": record.operation_id,
        "codemesh.module": record.module,
        "codemesh.entity": record.entity,
        "codemesh.verb": record.verb,
        "codemesh.status": record.status.value,
        "codemesh.created_at": record.created_at.isoformat(),
    }
    optional_attributes = {
        "codemesh.task.id": record.task_id,
        "codemesh.gate.id": record.gate_id,
        "codemesh.trace.id": record.trace_id,
        "codemesh.span.id": record.span_id,
        "codemesh.parent_span.id": record.parent_span_id,
    }
    for key, value in optional_attributes.items():
        if value is not None:
            attributes[key] = value
    for key, value in sorted(record.details.items()):
        normalized = _normalize_attribute_value(value)
        if normalized is None:
            continue
        attributes[f"codemesh.detail.{key}"] = normalized
    return attributes


def _normalize_attribute_value(value: object) -> OperationAttributeValue | None:
    scalar = _normalize_scalar(value)
    if scalar is not None:
        return scalar
    if value is None:
        return None
    if isinstance(value, list | tuple):
        return tuple(_normalize_sequence_item(item) for item in value)
    return _stringify_value(value)


def _normalize_scalar(value: object) -> OperationAttributeScalar | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str | int | float):
        return value
    return None


def _normalize_sequence_item(value: object) -> OperationAttributeScalar:
    scalar = _normalize_scalar(value)
    if scalar is not None:
        return scalar
    return _stringify_value(value)


def _stringify_value(value: object) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except TypeError:
        return str(value)


__all__ = [
    "CallbackOperationExporter",
    "CompositeOperationExporter",
    "JsonlOperationExporter",
    "OTelLikeOperationExporter",
    "OperationExportPayload",
    "OperationRecordExporter",
    "build_operation_attributes",
    "build_operation_export_payload",
]
