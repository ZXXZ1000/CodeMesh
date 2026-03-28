from __future__ import annotations

from uuid import uuid4

from codemesh.observability.models import (
    ModuleMetricsSummary,
    OperationMetricsSummary,
    OperationRecord,
    OperationStatus,
    TraceMetricsSummary,
    TraceSpanSummary,
    TraceTreeSummary,
)


class ObservabilityStore:
    def __init__(self) -> None:
        self._records: dict[str, list[OperationRecord]] = {}

    def append(
        self,
        *,
        mission_id: str,
        module: str,
        entity: str,
        verb: str,
        status: OperationStatus,
        task_id: str | None = None,
        gate_id: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
        details: dict[str, object] | None = None,
    ) -> OperationRecord:
        mission_records = self._records.setdefault(mission_id, [])
        resolved_trace_id, resolved_span_id = self._resolve_trace_context(
            mission_records,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
        )
        record = OperationRecord(
            mission_id=mission_id,
            operation_id=len(mission_records) + 1,
            module=module,
            entity=entity,
            verb=verb,
            event=f"{module}.{entity}.{verb}",
            status=status,
            task_id=task_id,
            gate_id=gate_id,
            trace_id=resolved_trace_id,
            span_id=resolved_span_id,
            parent_span_id=parent_span_id,
            details=dict(details or {}),
        )
        mission_records.append(record)
        return record.model_copy(deep=True)

    def list_records(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        status: OperationStatus | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> tuple[OperationRecord, ...]:
        records = self._records.get(mission_id, ())
        return tuple(
            record.model_copy(deep=True)
            for record in records
            if self._matches(
                record,
                task_id=task_id,
                status=status,
                module=module,
                trace_id=trace_id,
                span_id=span_id,
                parent_span_id=parent_span_id,
            )
        )

    def latest_operation_id(self, mission_id: str) -> int | None:
        records = self._records.get(mission_id)
        if not records:
            return None
        return records[-1].operation_id

    def metrics_summary(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> OperationMetricsSummary:
        records = self.list_records(
            mission_id,
            task_id=task_id,
            module=module,
            trace_id=trace_id,
        )
        module_counts: dict[str, dict[OperationStatus, int]] = {}
        overall = self._empty_counts()
        for record in records:
            self._increment_counts(overall, record.status)
            module_bucket = module_counts.setdefault(record.module, self._empty_counts())
            self._increment_counts(module_bucket, record.status)
        trace_ids = {record.trace_id for record in records if record.trace_id is not None}
        task_ids = {record.task_id for record in records if record.task_id is not None}
        module_summaries = tuple(
            self._build_module_summary(
                module_name,
                counts,
                records=tuple(record for record in records if record.module == module_name),
            )
            for module_name, counts in sorted(module_counts.items())
        )
        return OperationMetricsSummary(
            mission_id=mission_id,
            total_count=len(records),
            info_count=overall[OperationStatus.INFO],
            started_count=overall[OperationStatus.STARTED],
            succeeded_count=overall[OperationStatus.SUCCEEDED],
            failed_count=overall[OperationStatus.FAILED],
            blocked_count=overall[OperationStatus.BLOCKED],
            trace_count=len(trace_ids),
            distinct_task_count=len(task_ids),
            module_summaries=module_summaries,
        )

    def trace_summaries(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
    ) -> tuple[TraceMetricsSummary, ...]:
        records = self.list_records(
            mission_id,
            task_id=task_id,
            module=module,
        )
        traces: dict[str, list[OperationRecord]] = {}
        for record in records:
            if record.trace_id is None:
                continue
            traces.setdefault(record.trace_id, []).append(record)
        summaries = [
            self._build_trace_summary(mission_id, trace_id, trace_records)
            for trace_id, trace_records in sorted(traces.items())
        ]
        return tuple(summaries)

    def trace_tree(
        self,
        mission_id: str,
        trace_id: str,
    ) -> TraceTreeSummary | None:
        trace_records = self.list_records(mission_id, trace_id=trace_id)
        if not trace_records:
            return None
        children_by_parent: dict[str, list[str]] = {}
        for record in trace_records:
            if record.parent_span_id is None or record.span_id is None:
                continue
            children_by_parent.setdefault(record.parent_span_id, []).append(record.span_id)
        root_record = self._trace_root(trace_records)
        spans = tuple(
            TraceSpanSummary(
                mission_id=mission_id,
                trace_id=trace_id,
                span_id=record.span_id or "",
                parent_span_id=record.parent_span_id,
                event=record.event,
                module=record.module,
                entity=record.entity,
                verb=record.verb,
                status=record.status,
                task_id=record.task_id,
                gate_id=record.gate_id,
                created_at=record.created_at,
                child_span_ids=tuple(children_by_parent.get(record.span_id or "", ())),
                details=dict(record.details),
            )
            for record in trace_records
        )
        return TraceTreeSummary(
            mission_id=mission_id,
            trace_id=trace_id,
            root_span_id=root_record.span_id if root_record is not None else None,
            spans=spans,
        )

    def restore(
        self,
        mission_id: str,
        records: tuple[OperationRecord, ...],
    ) -> None:
        ordered = sorted(records, key=lambda record: record.operation_id)
        self._records[mission_id] = [record.model_copy(deep=True) for record in ordered]

    def _matches(
        self,
        record: OperationRecord,
        *,
        task_id: str | None,
        status: OperationStatus | None,
        module: str | None,
        trace_id: str | None,
        span_id: str | None,
        parent_span_id: str | None,
    ) -> bool:
        if task_id is not None and record.task_id != task_id:
            return False
        if status is not None and record.status != status:
            return False
        if module is not None and record.module != module:
            return False
        if trace_id is not None and record.trace_id != trace_id:
            return False
        if span_id is not None and record.span_id != span_id:
            return False
        if parent_span_id is not None and record.parent_span_id != parent_span_id:
            return False
        return True

    def _resolve_trace_context(
        self,
        records: list[OperationRecord],
        *,
        trace_id: str | None,
        span_id: str | None,
        parent_span_id: str | None,
    ) -> tuple[str, str]:
        resolved_span_id = span_id or self._generate_id()
        if trace_id is not None:
            return trace_id, resolved_span_id
        if parent_span_id is None:
            return self._generate_id(), resolved_span_id
        for record in reversed(records):
            if record.span_id == parent_span_id and record.trace_id is not None:
                return record.trace_id, resolved_span_id
        return parent_span_id, resolved_span_id

    def _build_module_summary(
        self,
        module: str,
        counts: dict[OperationStatus, int],
        *,
        records: tuple[OperationRecord, ...],
    ) -> ModuleMetricsSummary:
        trace_ids = {record.trace_id for record in records if record.trace_id is not None}
        task_ids = {record.task_id for record in records if record.task_id is not None}
        return ModuleMetricsSummary(
            module=module,
            total_count=sum(counts.values()),
            info_count=counts[OperationStatus.INFO],
            started_count=counts[OperationStatus.STARTED],
            succeeded_count=counts[OperationStatus.SUCCEEDED],
            failed_count=counts[OperationStatus.FAILED],
            blocked_count=counts[OperationStatus.BLOCKED],
            trace_count=len(trace_ids),
            task_count=len(task_ids),
        )

    def _build_trace_summary(
        self,
        mission_id: str,
        trace_id: str,
        records: list[OperationRecord],
    ) -> TraceMetricsSummary:
        ordered_records = sorted(records, key=lambda record: record.operation_id)
        overall = self._empty_counts()
        module_counts: dict[str, dict[OperationStatus, int]] = {}
        for record in ordered_records:
            self._increment_counts(overall, record.status)
            module_bucket = module_counts.setdefault(record.module, self._empty_counts())
            self._increment_counts(module_bucket, record.status)
        module_summaries = tuple(
            self._build_module_summary(
                module_name,
                counts,
                records=tuple(record for record in ordered_records if record.module == module_name),
            )
            for module_name, counts in sorted(module_counts.items())
        )
        root_record = self._trace_root(tuple(ordered_records))
        latest_record = ordered_records[-1]
        terminal_record = next(
            (
                record
                for record in reversed(ordered_records)
                if record.status in {
                    OperationStatus.SUCCEEDED,
                    OperationStatus.FAILED,
                    OperationStatus.BLOCKED,
                }
            ),
            latest_record,
        )
        task_ids = tuple(
            dict.fromkeys(
                record.task_id for record in ordered_records if record.task_id is not None
            )
        )
        return TraceMetricsSummary(
            mission_id=mission_id,
            trace_id=trace_id,
            root_span_id=root_record.span_id if root_record is not None else None,
            root_event=root_record.event if root_record is not None else None,
            root_status=root_record.status if root_record is not None else None,
            latest_event=latest_record.event,
            latest_status=latest_record.status,
            started_at=ordered_records[0].created_at,
            ended_at=terminal_record.created_at,
            total_count=len(ordered_records),
            info_count=overall[OperationStatus.INFO],
            started_count=overall[OperationStatus.STARTED],
            succeeded_count=overall[OperationStatus.SUCCEEDED],
            failed_count=overall[OperationStatus.FAILED],
            blocked_count=overall[OperationStatus.BLOCKED],
            task_ids=task_ids,
            module_summaries=module_summaries,
        )

    def _trace_root(
        self,
        records: tuple[OperationRecord, ...],
    ) -> OperationRecord | None:
        if not records:
            return None
        span_index = {
            record.span_id: record for record in records if record.span_id is not None
        }
        roots = [
            record
            for record in records
            if record.parent_span_id is None or record.parent_span_id not in span_index
        ]
        if roots:
            return min(roots, key=lambda record: record.operation_id)
        return min(records, key=lambda record: record.operation_id)

    def _empty_counts(self) -> dict[OperationStatus, int]:
        return {status: 0 for status in OperationStatus}

    def _increment_counts(
        self,
        counts: dict[OperationStatus, int],
        status: OperationStatus,
    ) -> None:
        counts[status] += 1

    def _generate_id(self) -> str:
        return uuid4().hex
