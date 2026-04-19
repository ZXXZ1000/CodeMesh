from __future__ import annotations

import pytest

from codemesh.missions import (
    CircularTaskDependencyError,
    MissingTaskDependencyError,
    build_execution_batches,
)
from codemesh.planning import (
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    TaskContract,
    Traceability,
)


def build_contract(
    task_id: str,
    *,
    depends_on: tuple[str, ...] = (),
    inputs: tuple[str, ...] | None = None,
    module: str = "missions",
) -> TaskContract:
    return TaskContract(
        task_id=task_id,
        title=f"title for {task_id}",
        goal=f"goal for {task_id}",
        module=module,
        scope_description=f"Implement task {task_id} within the {module} module boundary.",
        depends_on=depends_on,
        inputs=depends_on if inputs is None else inputs,
        tests=(f"tests/{module}/test_{task_id.lower()}.py",),
        docs=(f"src/codemesh/{module}/PROCESS.md", f"src/codemesh/{module}/README.md"),
        acceptance=(f"{task_id} passes declared checks",),
        filesystem_scope=FilesystemScope(owned_paths=(f"src/codemesh/{module}/",)),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref="option_memo_v1.md",
            architecture_module=module,
            acceptance_criteria_refs=(f"{task_id}-criterion",),
            decision_rationale=f"Deliver {task_id} before downstream work.",
        ),
        execution_protocol=ExecutionProtocol(
            process_doc_path=f"src/codemesh/{module}/PROCESS.md"
        ),
    )


def test_build_execution_batches_groups_independent_tasks_together() -> None:
    batches = build_execution_batches(
        [
            build_contract("T-2"),
            build_contract("T-1"),
            build_contract("T-3"),
        ]
    )

    assert batch_task_ids(batches) == (("T-1", "T-2", "T-3"),)


def test_build_execution_batches_splits_chain_dependencies() -> None:
    batches = build_execution_batches(
        [
            build_contract("T-2", depends_on=("T-1",)),
            build_contract("T-3", depends_on=("T-2",)),
            build_contract("T-1"),
        ]
    )

    assert batch_task_ids(batches) == (("T-1",), ("T-2",), ("T-3",))


def test_build_execution_batches_handles_diamond_dependency() -> None:
    batches = build_execution_batches(
        [
            build_contract("T-4", depends_on=("T-2", "T-3")),
            build_contract("T-1"),
            build_contract("T-3", depends_on=("T-1",)),
            build_contract("T-2", depends_on=("T-1",)),
        ]
    )

    assert batch_task_ids(batches) == (("T-1",), ("T-2", "T-3"), ("T-4",))


def test_build_execution_batches_rejects_missing_dependency() -> None:
    with pytest.raises(MissingTaskDependencyError) as exc_info:
        build_execution_batches([build_contract("T-2", depends_on=("T-1",))])

    error = exc_info.value
    assert error.task_id == "T-2"
    assert error.dependency_id == "T-1"


def test_build_execution_batches_rejects_circular_dependency() -> None:
    with pytest.raises(CircularTaskDependencyError) as exc_info:
        build_execution_batches(
            [
                build_contract("T-1", depends_on=("T-2",)),
                build_contract("T-2", depends_on=("T-1",)),
            ]
        )

    assert exc_info.value.task_ids == ("T-1", "T-2")


def test_build_execution_batches_keeps_stable_batch_order() -> None:
    first = build_execution_batches(
        [
            build_contract("T-4", depends_on=("T-2", "T-3")),
            build_contract("T-2", depends_on=("T-1",)),
            build_contract("T-1"),
            build_contract("T-3", depends_on=("T-1",)),
        ]
    )
    second = build_execution_batches(
        [
            build_contract("T-3", depends_on=("T-1",)),
            build_contract("T-1"),
            build_contract("T-4", depends_on=("T-2", "T-3")),
            build_contract("T-2", depends_on=("T-1",)),
        ]
    )

    assert batch_task_ids(first) == (("T-1",), ("T-2", "T-3"), ("T-4",))
    assert batch_task_ids(second) == batch_task_ids(first)


def batch_task_ids(
    batches: tuple[tuple[TaskContract, ...], ...],
) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(contract.task_id for contract in batch) for batch in batches)
