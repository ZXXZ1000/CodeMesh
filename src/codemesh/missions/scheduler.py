from __future__ import annotations

from collections import defaultdict

from codemesh.planning import TaskContract


class MissionSchedulingError(ValueError):
    """Base error for execution batch scheduling failures."""


class DuplicateTaskContractError(MissionSchedulingError):
    """Raised when multiple contracts declare the same task id."""

    def __init__(self, task_id: str) -> None:
        super().__init__(f"duplicate task contract detected: {task_id}")
        self.task_id = task_id


class MissingTaskDependencyError(MissionSchedulingError):
    """Raised when a contract depends on a task that is not present."""

    def __init__(self, task_id: str, dependency_id: str) -> None:
        super().__init__(
            f"task {task_id} depends on missing task contract {dependency_id}"
        )
        self.task_id = task_id
        self.dependency_id = dependency_id


class CircularTaskDependencyError(MissionSchedulingError):
    """Raised when the dependency graph cannot be topologically layered."""

    def __init__(self, task_ids: tuple[str, ...]) -> None:
        joined = ", ".join(task_ids)
        super().__init__(f"circular task dependency detected among: {joined}")
        self.task_ids = task_ids


def build_execution_batches(
    contracts: tuple[TaskContract, ...] | list[TaskContract],
) -> tuple[tuple[TaskContract, ...], ...]:
    """Build stable execution batches from task contracts.

    Each batch contains contracts whose declared dependencies are fully satisfied
    by earlier batches. Tasks in the same batch have no unresolved dependencies
    between them and are returned in stable `task_id` order.
    """

    contract_map = _build_contract_map(tuple(contracts))
    remaining_dependencies = _build_remaining_dependencies(contract_map)
    dependents = _build_dependents(remaining_dependencies)

    ready = sorted(
        task_id for task_id, dependencies in remaining_dependencies.items() if not dependencies
    )
    batches: list[tuple[TaskContract, ...]] = []
    scheduled: set[str] = set()

    while ready:
        batch_task_ids = tuple(ready)
        batches.append(tuple(contract_map[task_id] for task_id in batch_task_ids))
        scheduled.update(batch_task_ids)

        next_ready: set[str] = set()
        for task_id in batch_task_ids:
            for dependent_id in dependents[task_id]:
                dependencies = remaining_dependencies[dependent_id]
                if task_id not in dependencies:
                    continue
                dependencies.remove(task_id)
                if not dependencies and dependent_id not in scheduled:
                    next_ready.add(dependent_id)
        ready = sorted(next_ready)

    if len(scheduled) != len(contract_map):
        unresolved = tuple(
            sorted(task_id for task_id in contract_map if task_id not in scheduled)
        )
        raise CircularTaskDependencyError(unresolved)

    return tuple(batches)


def _build_contract_map(
    contracts: tuple[TaskContract, ...],
) -> dict[str, TaskContract]:
    contract_map: dict[str, TaskContract] = {}
    for contract in contracts:
        if contract.task_id in contract_map:
            raise DuplicateTaskContractError(contract.task_id)
        contract_map[contract.task_id] = contract
    return contract_map


def _build_remaining_dependencies(
    contract_map: dict[str, TaskContract],
) -> dict[str, set[str]]:
    remaining_dependencies: dict[str, set[str]] = {}
    for task_id, contract in contract_map.items():
        dependencies = set(contract.depends_on)
        missing_dependencies = sorted(
            dependency_id
            for dependency_id in dependencies
            if dependency_id not in contract_map
        )
        if missing_dependencies:
            raise MissingTaskDependencyError(task_id, missing_dependencies[0])
        remaining_dependencies[task_id] = dependencies
    return remaining_dependencies


def _build_dependents(
    remaining_dependencies: dict[str, set[str]],
) -> dict[str, tuple[str, ...]]:
    dependents: dict[str, list[str]] = defaultdict(list)
    for task_id, dependencies in remaining_dependencies.items():
        for dependency_id in dependencies:
            dependents[dependency_id].append(task_id)
        dependents.setdefault(task_id, [])
    return {
        task_id: tuple(sorted(dependent_ids))
        for task_id, dependent_ids in dependents.items()
    }


__all__ = [
    "CircularTaskDependencyError",
    "DuplicateTaskContractError",
    "MissingTaskDependencyError",
    "MissionSchedulingError",
    "build_execution_batches",
]
