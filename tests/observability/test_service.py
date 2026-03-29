import json

from codemesh.app import build_runtime
from codemesh.observability import (
    CallbackOperationExporter,
    CompositeOperationExporter,
    JsonlOperationExporter,
    ObservabilityStore,
    OperationDiagnosisSeverity,
    OperationDiagnosisSurface,
    OperationExportPayload,
    OperationRecord,
    OperationRecordExporter,
    OperationStatus,
    OTelLikeOperationExporter,
)


def test_append_and_list_records_for_mission() -> None:
    store = ObservabilityStore()

    first = store.append(
        mission_id="M-1",
        module="missions",
        entity="gate",
        verb="decide",
        status=OperationStatus.SUCCEEDED,
        gate_id="gate_a",
        details={"action": "approve"},
    )
    second = store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        details={"reason": "executor blocked"},
    )

    records = store.list_records("M-1")

    assert tuple(record.operation_id for record in records) == (1, 2)
    assert records == (first, second)
    assert store.latest_operation_id("M-1") == 2
    assert first.trace_id is not None
    assert first.span_id is not None
    assert first.parent_span_id is None
    assert second.trace_id is not None
    assert second.span_id is not None


def test_filter_records_by_task_status_and_module() -> None:
    store = ObservabilityStore()
    root = store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
    )
    blocked = store.append(
        mission_id="M-1",
        module="execution",
        entity="workspace",
        verb="merge",
        status=OperationStatus.BLOCKED,
        task_id="T-2",
        parent_span_id=root.span_id,
        details={"reason": "merge conflict"},
    )
    store.append(
        mission_id="M-1",
        module="qa",
        entity="task",
        verb="evaluate",
        status=OperationStatus.SUCCEEDED,
        task_id="T-2",
    )

    assert store.list_records("M-1", task_id="T-2") == (
        blocked,
        store.list_records("M-1", task_id="T-2")[1],
    )
    assert store.list_records("M-1", status=OperationStatus.BLOCKED) == (blocked,)
    assert tuple(record.event for record in store.list_records("M-1", module="execution")) == (
        "execution.task.run",
        "execution.workspace.merge",
    )
    assert store.list_records("M-1", trace_id=root.trace_id)[:2] == (
        root,
        blocked,
    )
    assert store.list_records("M-1", parent_span_id=root.span_id) == (blocked,)


def test_append_inherits_trace_context_from_parent_span() -> None:
    store = ObservabilityStore()
    root = store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    child = store.append(
        mission_id="M-1",
        module="planning",
        entity="task",
        verb="expand",
        status=OperationStatus.STARTED,
        task_id="T-1",
        parent_span_id=root.span_id,
    )
    grandchild = store.append(
        mission_id="M-1",
        module="planning",
        entity="task",
        verb="complete",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
        parent_span_id=child.span_id,
    )

    assert root.trace_id is not None
    assert child.trace_id == root.trace_id
    assert grandchild.trace_id == root.trace_id
    assert child.parent_span_id == root.span_id
    assert grandchild.parent_span_id == child.span_id
    assert len({root.span_id, child.span_id, grandchild.span_id}) == 3
    assert store.list_records("M-1", trace_id=root.trace_id) == (root, child, grandchild)


def test_metrics_summary_counts_statuses_and_modules() -> None:
    store = ObservabilityStore()
    root = store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
        trace_id=root.trace_id,
    )
    store.append(
        mission_id="M-1",
        module="execution",
        entity="workspace",
        verb="merge",
        status=OperationStatus.BLOCKED,
        task_id="T-2",
        trace_id=root.trace_id,
    )
    store.append(
        mission_id="M-1",
        module="qa",
        entity="task",
        verb="evaluate",
        status=OperationStatus.FAILED,
        task_id="T-2",
    )

    summary = store.metrics_summary("M-1")
    modules = {item.module: item for item in summary.module_summaries}

    assert summary.total_count == 4
    assert summary.started_count == 1
    assert summary.succeeded_count == 1
    assert summary.failed_count == 1
    assert summary.blocked_count == 1
    assert summary.trace_count == 2
    assert summary.distinct_task_count == 2
    assert summary.diagnosis.severity == OperationDiagnosisSeverity.CRITICAL
    assert (
        summary.diagnosis.recommended_surface
        == OperationDiagnosisSurface.OPERATION_TRACE_TREE
    )
    assert summary.diagnosis.latest_failure_event == "execution.workspace.merge"
    assert summary.diagnosis.latest_trace_id == root.trace_id
    assert summary.diagnosis.latest_task_id == "T-2"
    assert summary.diagnosis.primary_inspect_selector == "operations-traces"
    assert summary.diagnosis.suggested_inspect_selectors == (
        "operations-traces",
        "operation-trace-tree",
        "operations-summary",
    )
    assert modules["execution"].total_count == 2
    assert modules["execution"].succeeded_count == 1
    assert modules["execution"].blocked_count == 1
    assert modules["execution"].trace_count == 1
    assert modules["execution"].task_count == 2
    assert modules["missions"].started_count == 1
    assert modules["qa"].failed_count == 1

    trace_summary = store.metrics_summary("M-1", trace_id=root.trace_id)
    trace_modules = {item.module: item for item in trace_summary.module_summaries}

    assert trace_summary.total_count == 3
    assert trace_summary.failed_count == 0
    assert trace_summary.trace_count == 1
    assert trace_summary.diagnosis.severity == OperationDiagnosisSeverity.WARNING
    assert (
        trace_summary.diagnosis.recommended_surface
        == OperationDiagnosisSurface.OPERATION_TRACE_TREE
    )
    assert set(trace_modules) == {"execution", "missions"}


def test_metrics_summary_diagnosis_prioritizes_repository_qa_report() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="execution",
        entity="workspace",
        verb="merge",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        trace_id="M-1:task:T-1",
        details={"reason": "merge conflict"},
    )
    store.append(
        mission_id="M-1",
        module="qa",
        entity="repository",
        verb="evaluate",
        status=OperationStatus.FAILED,
        trace_id="M-1:repository:qa",
        details={"failed_checks": ("import-linter", "readme")},
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.CRITICAL
    assert (
        summary.diagnosis.recommended_surface
        == OperationDiagnosisSurface.REPOSITORY_QA_REPORT
    )
    assert summary.diagnosis.latest_failure_event == "qa.repository.evaluate"
    assert summary.diagnosis.latest_trace_id == "M-1:repository:qa"
    assert summary.diagnosis.latest_task_id is None
    assert "import-linter" in summary.diagnosis.reason
    assert summary.diagnosis.primary_inspect_selector == "repository-qa-report"


def test_metrics_summary_diagnosis_recommends_governance_surface() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="governance",
        entity="governance",
        verb="review",
        status=OperationStatus.FAILED,
        trace_id="M-1:governance",
        details={"reason": "approval quorum missing"},
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.CRITICAL
    assert (
        summary.diagnosis.recommended_surface
        == OperationDiagnosisSurface.GOVERNANCE
    )
    assert summary.diagnosis.latest_failure_event == "governance.governance.review"
    assert summary.diagnosis.latest_trace_id == "M-1:governance"
    assert "approval quorum missing" in summary.diagnosis.reason
    assert summary.diagnosis.primary_inspect_selector == "governance"


def test_metrics_summary_diagnosis_identifies_execution_timeout_blocker() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        trace_id="M-1:task:T-1",
        details={
            "adapter_failure_category": "timeout",
            "executor_failure_kind": "command_timeout",
            "retry_directive": "retry",
            "adapter_retry_count": 2,
            "adapter_attempt_count": 3,
            "adapter_timeout_seconds": 0.05,
            "blocked_reason": "command executor timed out after 0.05 seconds",
        },
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.WARNING
    assert (
        summary.diagnosis.recommended_surface
        == OperationDiagnosisSurface.OPERATION_TRACE_TREE
    )
    assert summary.diagnosis.latest_failure_event == "execution.task.run"
    assert summary.diagnosis.latest_trace_id == "M-1:task:T-1"
    assert summary.diagnosis.latest_task_id == "T-1"
    assert "timed out after 0.05 seconds" in summary.diagnosis.reason
    assert "3 attempts" in summary.diagnosis.reason


def test_metrics_summary_diagnosis_identifies_execution_retry_exhaustion() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        trace_id="M-1:task:T-1",
        details={
            "adapter_failure_category": "exit_nonzero",
            "executor_failure_kind": "command_exit_nonzero",
            "retry_directive": "retry",
            "adapter_retry_count": 2,
            "adapter_attempt_count": 3,
            "blocked_reason": "retryable exit",
        },
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.WARNING
    assert "exhausted local retries" in summary.diagnosis.reason
    assert "exit_nonzero" in summary.diagnosis.reason
    assert "retryable exit" in summary.diagnosis.reason


def test_metrics_summary_diagnosis_identifies_execution_adapter_start_failure() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        trace_id="M-1:task:T-1",
        details={
            "adapter_failure_category": "start_failed",
            "executor_failure_kind": "command_start_failed",
            "retry_directive": "escalate",
            "adapter_attempt_count": 1,
            "blocked_reason": "command executor failed to start: missing binary",
        },
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.WARNING
    assert "failed to start" in summary.diagnosis.reason
    assert "missing binary" in summary.diagnosis.reason


def test_metrics_summary_diagnosis_defaults_to_timeline_when_healthy() -> None:
    store = ObservabilityStore()
    store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
    )

    summary = store.metrics_summary("M-1")

    assert summary.diagnosis.severity == OperationDiagnosisSeverity.HEALTHY
    assert summary.diagnosis.recommended_surface == OperationDiagnosisSurface.TIMELINE
    assert summary.diagnosis.latest_failure_event is None
    assert summary.diagnosis.latest_trace_id is None
    assert summary.diagnosis.latest_task_id is None
    assert summary.diagnosis.reason == "No failed or blocked operations detected."
    assert summary.diagnosis.primary_inspect_selector == "timeline"
    assert summary.diagnosis.suggested_inspect_selectors == (
        "timeline",
        "operations-summary",
    )


def test_trace_summaries_group_records_by_trace() -> None:
    store = ObservabilityStore()
    root = store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    child = store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
        parent_span_id=root.span_id,
    )
    store.append(
        mission_id="M-1",
        module="qa",
        entity="task",
        verb="evaluate",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
        parent_span_id=child.span_id,
    )
    store.append(
        mission_id="M-1",
        module="governance",
        entity="proposal",
        verb="record",
        status=OperationStatus.INFO,
    )

    summaries = store.trace_summaries("M-1")

    assert len(summaries) == 2
    primary = next(summary for summary in summaries if summary.trace_id == root.trace_id)
    assert primary.root_span_id == root.span_id
    assert primary.root_event == "missions.mission.start"
    assert primary.root_status == OperationStatus.STARTED
    assert primary.latest_event == "qa.task.evaluate"
    assert primary.latest_status == OperationStatus.SUCCEEDED
    assert primary.total_count == 3
    assert primary.task_ids == ("T-1",)
    assert {item.module for item in primary.module_summaries} == {"execution", "missions", "qa"}


def test_trace_tree_returns_parent_child_structure() -> None:
    store = ObservabilityStore()
    root = store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    child = store.append(
        mission_id="M-1",
        module="planning",
        entity="task",
        verb="expand",
        status=OperationStatus.STARTED,
        task_id="T-1",
        parent_span_id=root.span_id,
    )
    grandchild = store.append(
        mission_id="M-1",
        module="planning",
        entity="task",
        verb="complete",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
        parent_span_id=child.span_id,
    )

    tree = store.trace_tree("M-1", root.trace_id or "")

    assert tree is not None
    assert tree.root_span_id == root.span_id
    nodes = {node.span_id: node for node in tree.spans}
    assert nodes[root.span_id].child_span_ids == (child.span_id,)
    assert nodes[child.span_id].child_span_ids == (grandchild.span_id,)
    assert nodes[grandchild.span_id].child_span_ids == ()


def test_restore_preserves_ordering_and_trace_fields() -> None:
    store = ObservabilityStore()
    restored = (
        store.append(
            mission_id="M-ignored",
            module="missions",
            entity="mission",
            verb="start",
            status=OperationStatus.STARTED,
        ),
        store.append(
            mission_id="M-ignored",
            module="execution",
            entity="task",
            verb="run",
            status=OperationStatus.SUCCEEDED,
            task_id="T-1",
        ),
    )
    other = ObservabilityStore()
    other.restore("M-2", tuple(reversed(restored)))

    records = other.list_records("M-2")
    summary = other.metrics_summary("M-2")

    assert len(records) == 2
    assert records[0].operation_id == 1
    assert records[0].event == "missions.mission.start"
    assert records[0].trace_id is not None
    assert records[0].span_id is not None
    assert records[1].operation_id == 2
    assert records[1].task_id == "T-1"
    assert records[1].trace_id is not None
    assert records[1].span_id is not None
    assert summary.total_count == 2
    assert summary.started_count == 1
    assert summary.succeeded_count == 1


def test_append_exports_records_to_mission_jsonl(tmp_path) -> None:
    exporter = JsonlOperationExporter(tmp_path / "missions")
    store = ObservabilityStore(exporter=exporter)

    first = store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )
    second = store.append(
        mission_id="M-2",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-2",
    )

    first_lines = exporter.export_path("M-1").read_text(encoding="utf-8").splitlines()
    second_lines = exporter.export_path("M-2").read_text(encoding="utf-8").splitlines()

    assert [json.loads(line)["operation_id"] for line in first_lines] == [1]
    assert [json.loads(line)["operation_id"] for line in second_lines] == [1]
    assert json.loads(first_lines[0])["event"] == first.event
    assert json.loads(second_lines[0])["task_id"] == second.task_id


def test_composite_exporter_fans_out_to_multiple_exporters(tmp_path) -> None:
    class CollectingExporter(OperationRecordExporter):
        def __init__(self) -> None:
            self.records: list[OperationRecord] = []

        def export(self, record: OperationRecord) -> None:
            self.records.append(record)

    jsonl_exporter = JsonlOperationExporter(tmp_path / "missions")
    collecting_exporter = CollectingExporter()
    store = ObservabilityStore(
        exporter=CompositeOperationExporter((jsonl_exporter, collecting_exporter))
    )

    record = store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
    )

    lines = jsonl_exporter.export_path("M-1").read_text(encoding="utf-8").splitlines()

    assert [json.loads(line)["operation_id"] for line in lines] == [1]
    assert collecting_exporter.records == [record]


def test_composite_exporter_keeps_fan_out_when_one_exporter_fails() -> None:
    class FailingExporter(OperationRecordExporter):
        def __init__(self) -> None:
            self.calls = 0

        def export(self, record: OperationRecord) -> None:
            self.calls += 1
            raise RuntimeError(f"failed to export {record.operation_id}")

    class CollectingExporter(OperationRecordExporter):
        def __init__(self) -> None:
            self.records: list[OperationRecord] = []

        def export(self, record: OperationRecord) -> None:
            self.records.append(record)

    failing_exporter = FailingExporter()
    collecting_exporter = CollectingExporter()
    store = ObservabilityStore(
        exporter=CompositeOperationExporter((failing_exporter, collecting_exporter))
    )

    record = store.append(
        mission_id="M-1",
        module="execution",
        entity="workspace",
        verb="merge",
        status=OperationStatus.BLOCKED,
        task_id="T-1",
        details={"reason": "merge conflict"},
    )

    assert failing_exporter.calls == 1
    assert collecting_exporter.records == [record]
    assert store.list_records("M-1") == (record,)


def test_callback_exporter_receives_structured_payload_attributes() -> None:
    payloads: list[OperationExportPayload] = []
    store = ObservabilityStore(exporter=CallbackOperationExporter(payloads.append))

    record = store.append(
        mission_id="M-1",
        module="qa",
        entity="repository",
        verb="evaluate",
        status=OperationStatus.FAILED,
        trace_id="trace-1",
        span_id="span-1",
        details={
            "failed_checks": ["import-linter", "readme"],
            "summary": {"score": 0.5},
            "attempt": 2,
        },
    )

    assert len(payloads) == 1
    payload = payloads[0]
    assert payload.event_name == "qa.repository.evaluate"
    assert payload.record == record
    assert payload.attributes["codemesh.event"] == "qa.repository.evaluate"
    assert payload.attributes["codemesh.module"] == "qa"
    assert payload.attributes["codemesh.status"] == "failed"
    assert payload.attributes["codemesh.trace.id"] == "trace-1"
    assert payload.attributes["codemesh.span.id"] == "span-1"
    assert payload.attributes["codemesh.detail.failed_checks"] == (
        "import-linter",
        "readme",
    )
    assert payload.attributes["codemesh.detail.summary"] == '{"score": 0.5}'
    assert payload.attributes["codemesh.detail.attempt"] == 2


def test_otel_like_exporter_emits_event_name_and_attributes() -> None:
    emitted: list[tuple[str, dict[str, object]]] = []

    def emit(event_name: str, attributes: dict[str, object]) -> None:
        emitted.append((event_name, attributes))

    store = ObservabilityStore(exporter=OTelLikeOperationExporter(emit))

    store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
        trace_id="trace-1",
        parent_span_id="root",
    )

    assert len(emitted) == 1
    event_name, attributes = emitted[0]
    assert event_name == "missions.mission.start"
    assert attributes["codemesh.trace.id"] == "trace-1"
    assert attributes["codemesh.parent_span.id"] == "root"
    assert attributes["codemesh.status"] == "started"


def test_exporter_failure_does_not_interrupt_append_or_list_records() -> None:
    class FailingExporter(OperationRecordExporter):
        def __init__(self) -> None:
            self.calls = 0

        def export(self, record: OperationRecord) -> None:
            self.calls += 1
            raise RuntimeError(f"failed to export {record.operation_id}")

    exporter = FailingExporter()
    store = ObservabilityStore(exporter=exporter)

    record = store.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
    )

    assert exporter.calls == 1
    assert record.operation_id == 1
    assert store.latest_operation_id("M-1") == 1
    assert store.list_records("M-1") == (record,)


def test_restore_does_not_reexport_existing_records_and_next_append_stays_unique(
    tmp_path,
) -> None:
    exporter = JsonlOperationExporter(tmp_path / "missions")
    original = ObservabilityStore(exporter=exporter)
    restored_records = (
        original.append(
            mission_id="M-1",
            module="missions",
            entity="mission",
            verb="start",
            status=OperationStatus.STARTED,
        ),
        original.append(
            mission_id="M-1",
            module="planning",
            entity="task",
            verb="expand",
            status=OperationStatus.SUCCEEDED,
            task_id="T-1",
        ),
    )

    reloaded = ObservabilityStore(exporter=exporter)
    reloaded.restore("M-1", restored_records)
    third = reloaded.append(
        mission_id="M-1",
        module="execution",
        entity="task",
        verb="run",
        status=OperationStatus.SUCCEEDED,
        task_id="T-1",
    )

    lines = exporter.export_path("M-1").read_text(encoding="utf-8").splitlines()

    assert [json.loads(line)["operation_id"] for line in lines] == [1, 2, 3]
    assert third.operation_id == 3
    assert reloaded.list_records("M-1")[-1] == third


def test_build_runtime_with_state_root_auto_configures_jsonl_exporter(tmp_path) -> None:
    project_root = tmp_path / "workspace"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=project_root, state_root=state_root)

    runtime.observability_store.append(
        mission_id="M-1",
        module="missions",
        entity="mission",
        verb="start",
        status=OperationStatus.STARTED,
    )

    export_path = state_root.resolve() / "missions" / "M-1" / "operations.jsonl"

    assert export_path.exists()
    assert json.loads(export_path.read_text(encoding="utf-8").strip())["mission_id"] == "M-1"
