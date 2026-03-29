from __future__ import annotations

from uuid import uuid4

from codemesh.observability.exporters import OperationRecordExporter
from codemesh.observability.models import (
    ModuleMetricsSummary,
    OperationDiagnosis,
    OperationDiagnosisSeverity,
    OperationDiagnosisSurface,
    OperationMetricsSummary,
    OperationRecord,
    OperationStatus,
    TraceMetricsSummary,
    TraceSpanSummary,
    TraceTreeSummary,
)


class ObservabilityStore:
    def __init__(self, exporter: OperationRecordExporter | None = None) -> None:
        self._exporter = exporter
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
        self._export(record)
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
            diagnosis=self._build_diagnosis(records),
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

    def clear_mission(self, mission_id: str) -> None:
        self._records.pop(mission_id, None)

    def _export(self, record: OperationRecord) -> None:
        if self._exporter is None:
            return
        try:
            # The store keeps the outer best-effort contract even when exporters
            # fan out to additional sinks or callback adapters.
            self._exporter.export(record.model_copy(deep=True))
        except Exception:
            # Export is best-effort and must never break append callers.
            return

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

    def _build_diagnosis(
        self,
        records: tuple[OperationRecord, ...],
    ) -> OperationDiagnosis:
        severity = (
            OperationDiagnosisSeverity.CRITICAL
            if any(record.status == OperationStatus.FAILED for record in records)
            else (
                OperationDiagnosisSeverity.WARNING
                if any(record.status == OperationStatus.BLOCKED for record in records)
                else OperationDiagnosisSeverity.HEALTHY
            )
        )
        if severity == OperationDiagnosisSeverity.HEALTHY:
            primary_selector, suggested_selectors = self._selectors_for_surface(
                OperationDiagnosisSurface.TIMELINE
            )
            return OperationDiagnosis(
                severity=severity,
                primary_inspect_selector=primary_selector,
                suggested_inspect_selectors=suggested_selectors,
            )
        rules = (
            (
                "qa",
                "repository",
                "evaluate",
                None,
                OperationDiagnosisSurface.REPOSITORY_QA_REPORT,
                "Repository QA reported a blocking verdict.",
            ),
            (
                "execution",
                None,
                None,
                {"workspace", "task"},
                OperationDiagnosisSurface.OPERATION_TRACE_TREE,
                "Execution task/workspace is the active blocker.",
            ),
            (
                "governance",
                None,
                None,
                None,
                OperationDiagnosisSurface.GOVERNANCE,
                "Governance review failed or blocked progress.",
            ),
            (
                "qa",
                None,
                None,
                None,
                OperationDiagnosisSurface.EXECUTION_REPORTS,
                "Task or branch QA reported a non-passing verdict.",
            ),
            (None, None, None, None, OperationDiagnosisSurface.TIMELINE, None),
        )
        for module, entity, verb, entities, surface, prefix in rules:
            for record in reversed(records):
                if record.status not in {OperationStatus.FAILED, OperationStatus.BLOCKED}:
                    continue
                if module is not None and record.module != module:
                    continue
                if entity is not None and record.entity != entity:
                    continue
                if verb is not None and record.verb != verb:
                    continue
                if entities is not None and record.entity not in entities:
                    continue
                reason = self._diagnosis_reason(record, prefix=prefix)
                primary_selector, suggested_selectors = self._selectors_for_surface(surface)
                return OperationDiagnosis(
                    severity=severity,
                    recommended_surface=surface,
                    reason=reason,
                    latest_failure_event=record.event,
                    latest_trace_id=record.trace_id,
                    latest_task_id=record.task_id,
                    primary_inspect_selector=primary_selector,
                    suggested_inspect_selectors=suggested_selectors,
                )
        primary_selector, suggested_selectors = self._selectors_for_surface(
            OperationDiagnosisSurface.TIMELINE
        )
        return OperationDiagnosis(
            severity=severity,
            primary_inspect_selector=primary_selector,
            suggested_inspect_selectors=suggested_selectors,
        )

    def _selectors_for_surface(
        self,
        surface: OperationDiagnosisSurface,
    ) -> tuple[str, tuple[str, ...]]:
        mapping: dict[OperationDiagnosisSurface, tuple[str, ...]] = {
            OperationDiagnosisSurface.TIMELINE: ("timeline", "operations-summary"),
            OperationDiagnosisSurface.REPOSITORY_QA_REPORT: (
                "repository-qa-report",
                "operations-diagnosis",
                "operations-summary",
            ),
            OperationDiagnosisSurface.EXECUTION_REPORTS: (
                "execution-reports",
                "qa-reports",
                "operations-summary",
            ),
            OperationDiagnosisSurface.OPERATION_TRACE_TREE: (
                "operations-traces",
                "operation-trace-tree",
                "operations-summary",
            ),
            OperationDiagnosisSurface.GOVERNANCE: (
                "governance",
                "proposals",
                "operations-summary",
            ),
        }
        selectors = mapping.get(surface, ("timeline",))
        return selectors[0], selectors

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

    def _diagnosis_reason(
        self,
        record: OperationRecord,
        *,
        prefix: str | None,
    ) -> str:
        if record.module == "execution" and record.entity in {"task", "workspace"}:
            reason = self._execution_diagnosis_reason(record)
            if reason is not None:
                return reason
        detail = self._diagnosis_detail(record)
        reason = prefix or f"Latest unhealthy operation is {record.event}."
        if detail is not None:
            reason = f"{reason} {detail}"
        return reason

    def _diagnosis_detail(self, record: OperationRecord) -> str | None:
        for key in ("reason", "blocked_reason", "summary"):
            value = record.details.get(key)
            if isinstance(value, str) and value:
                return value
        failed_checks = record.details.get("failed_checks")
        if isinstance(failed_checks, list | tuple) and failed_checks:
            checks = ", ".join(str(item) for item in failed_checks)
            return f"failed_checks={checks}"
        return None

    def _execution_diagnosis_reason(self, record: OperationRecord) -> str | None:
        details = record.details
        failure_category = self._detail_text(details.get("adapter_failure_category"))
        failure_kind = self._detail_text(details.get("executor_failure_kind"))
        retry_directive = self._detail_text(details.get("retry_directive"))
        retry_count = self._detail_int(details.get("adapter_retry_count"))
        attempt_count = self._detail_int(details.get("adapter_attempt_count"))
        timeout_seconds = self._detail_float(details.get("adapter_timeout_seconds"))

        if (
            failure_category is None
            and failure_kind is None
            and retry_directive is None
            and retry_count is None
            and attempt_count is None
            and timeout_seconds is None
        ):
            return None

        resolved_attempts = attempt_count
        if resolved_attempts is None and retry_count is not None:
            resolved_attempts = retry_count + 1

        if failure_category == "timeout" or failure_kind == "command_timeout":
            prefix = "Execution adapter timed out before producing a report."
            if timeout_seconds is not None:
                prefix = f"Execution adapter timed out after {timeout_seconds:g} seconds."
            if retry_count is not None and retry_count > 0 and resolved_attempts is not None:
                prefix = (
                    "Execution adapter exhausted local retries after "
                    f"{resolved_attempts} attempts and timed out after {timeout_seconds:g} seconds."
                    if timeout_seconds is not None
                    else "Execution adapter exhausted local retries after "
                    f"{resolved_attempts} attempts due to timeout."
                )
            return self._append_execution_detail(prefix, record)

        if retry_directive == "retry" and retry_count is not None and retry_count > 0:
            if resolved_attempts is not None:
                prefix = (
                    f"Execution adapter exhausted local retries after {resolved_attempts} attempts."
                )
            else:
                prefix = "Execution adapter exhausted local retries."
            if failure_category is not None:
                prefix = f"{prefix} Final adapter failure category={failure_category}."
            return self._append_execution_detail(prefix, record)

        if failure_category == "start_failed" or failure_kind == "command_start_failed":
            return self._append_execution_detail("Execution adapter failed to start.", record)

        if failure_category == "protocol":
            return self._append_execution_detail(
                "Execution adapter returned a protocol-invalid response.",
                record,
            )

        if failure_category == "exit_nonzero" or failure_kind == "command_exit_nonzero":
            return self._append_execution_detail(
                "Execution adapter exited with a non-zero status.",
                record,
            )

        return self._append_execution_detail("Execution adapter failed.", record)

    def _append_execution_detail(self, prefix: str, record: OperationRecord) -> str:
        detail = self._diagnosis_detail(record)
        if detail is None:
            return prefix
        return f"{prefix} {detail}"

    def _detail_text(self, value: object) -> str | None:
        if isinstance(value, str) and value:
            return value
        return None

    def _detail_int(self, value: object) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        return None

    def _detail_float(self, value: object) -> float | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int | float):
            return float(value)
        return None
