from codemesh.observability import ObservabilityStore, OperationStatus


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
    assert set(trace_modules) == {"execution", "missions"}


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
