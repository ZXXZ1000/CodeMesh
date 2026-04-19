from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rich.console import Console
from rich.text import Text
from rich.tree import Tree


@dataclass(frozen=True, slots=True)
class _RenderNode:
    task_id: str
    name: str
    node_type: str
    depends_on: tuple[str, ...]
    children: tuple[str, ...]
    branch_scope: tuple[str, ...]


STATUS_STYLE_MAP = {
    "PASS": "green",
    "RUNNING": "yellow",
    "FAIL": "red",
    "PENDING": "bright_black",
}


def render_task_tree(
    task_tree: Any,
    *,
    contracts: Sequence[Any] = (),
    execution_reports: Sequence[Any] = (),
    branch_acceptance_reports: Sequence[Any] = (),
    color: bool = True,
    width: int = 100,
) -> str:
    nodes = _normalize_nodes(task_tree)
    if not nodes:
        return "Task Tree\n(no tasks)"

    contract_map = _normalize_contracts(contracts)
    execution_status_map = _normalize_execution_reports(execution_reports)
    branch_status_map = _normalize_branch_reports(branch_acceptance_reports)

    child_ids = {child_id for node in nodes.values() for child_id in node.children}
    top_level_ids = [
        task_id
        for task_id, node in nodes.items()
        if task_id not in child_ids or node.node_type == "branch"
    ]
    top_level_ids = list(dict.fromkeys(top_level_ids))

    root = Tree("Task Tree", guide_style="dim")
    rendered: set[str] = set()
    for task_id in top_level_ids:
        _add_tree_node(
            root,
            task_id=task_id,
            nodes=nodes,
            contract_map=contract_map,
            execution_status_map=execution_status_map,
            branch_status_map=branch_status_map,
            rendered=rendered,
        )
    for task_id in nodes:
        if task_id in rendered:
            continue
        _add_tree_node(
            root,
            task_id=task_id,
            nodes=nodes,
            contract_map=contract_map,
            execution_status_map=execution_status_map,
            branch_status_map=branch_status_map,
            rendered=rendered,
        )

    console = Console(
        record=True,
        width=width,
        force_terminal=color,
        color_system="truecolor" if color else None,
    )
    console.print(root)
    return console.export_text(styles=color).rstrip()


def _add_tree_node(
    parent: Tree,
    *,
    task_id: str,
    nodes: dict[str, _RenderNode],
    contract_map: dict[str, tuple[str, ...]],
    execution_status_map: dict[str, str],
    branch_status_map: dict[str, str],
    rendered: set[str],
) -> None:
    if task_id in rendered:
        return
    node = nodes.get(task_id)
    if node is None:
        return
    rendered.add(task_id)
    branch = parent.add(
        _build_label(
            node,
            contract_map=contract_map,
            execution_status_map=execution_status_map,
            branch_status_map=branch_status_map,
            nodes=nodes,
        )
    )
    for child_id in node.children:
        _add_tree_node(
            branch,
            task_id=child_id,
            nodes=nodes,
            contract_map=contract_map,
            execution_status_map=execution_status_map,
            branch_status_map=branch_status_map,
            rendered=rendered,
        )


def _build_label(
    node: _RenderNode,
    *,
    contract_map: dict[str, tuple[str, ...]],
    execution_status_map: dict[str, str],
    branch_status_map: dict[str, str],
    nodes: dict[str, _RenderNode],
) -> Text:
    status = _resolve_status(
        node,
        execution_status_map=execution_status_map,
        branch_status_map=branch_status_map,
        nodes=nodes,
    )
    label = Text()
    label.append(f"{node.task_id} ", style="bold")
    label.append(node.name)
    label.append(" ")
    label.append(f"[{status}]", style=STATUS_STYLE_MAP[status])

    if node.node_type == "branch":
        label.append(" · branch", style="cyan")
        scope = _format_paths(node.branch_scope)
        if scope:
            label.append(f" · scope: {scope}", style="cyan")
        label.append(f" · children: {len(node.children)}", style="dim")
    else:
        owned_paths = _format_paths(contract_map.get(node.task_id, ()))
        if owned_paths:
            label.append(f" · owned: {owned_paths}", style="cyan")

    if node.depends_on:
        label.append(f" · depends: {', '.join(node.depends_on)}", style="dim")
    return label


def _resolve_status(
    node: _RenderNode,
    *,
    execution_status_map: dict[str, str],
    branch_status_map: dict[str, str],
    nodes: dict[str, _RenderNode],
) -> str:
    if node.node_type == "branch":
        explicit_status = branch_status_map.get(node.task_id)
        if explicit_status is not None:
            return explicit_status
        child_statuses = [
            _resolve_status(
                nodes[child_id],
                execution_status_map=execution_status_map,
                branch_status_map=branch_status_map,
                nodes=nodes,
            )
            for child_id in node.children
            if child_id in nodes
        ]
        if not child_statuses:
            return "PENDING"
        if any(status == "FAIL" for status in child_statuses):
            return "FAIL"
        if any(status == "RUNNING" for status in child_statuses):
            return "RUNNING"
        if all(status == "PASS" for status in child_statuses):
            return "RUNNING"
        if any(status == "PASS" for status in child_statuses):
            return "RUNNING"
        return "PENDING"
    return execution_status_map.get(node.task_id, "PENDING")


def _normalize_nodes(task_tree: Any) -> dict[str, _RenderNode]:
    payload = _dump_model(task_tree)
    if not isinstance(payload, Mapping):
        return {}

    nodes_payload = payload.get("nodes")
    if isinstance(nodes_payload, Sequence) and not isinstance(nodes_payload, str | bytes):
        nodes = [_coerce_node(item) for item in nodes_payload]
        return {
            node.task_id: node
            for node in nodes
            if node is not None
        }

    single_node = _coerce_node(payload)
    if single_node is None:
        return {}
    return {single_node.task_id: single_node}


def _coerce_node(raw: Any) -> _RenderNode | None:
    payload = _dump_model(raw)
    if not isinstance(payload, Mapping):
        return None

    task_id = payload.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        return None
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        name = payload.get("title")
    if not isinstance(name, str) or not name.strip():
        name = task_id

    branch_acceptance = payload.get("branch_acceptance")
    branch_scope: tuple[str, ...] = ()
    if isinstance(branch_acceptance, Mapping):
        branch_scope = _coerce_path_tuple(branch_acceptance.get("scope"))

    return _RenderNode(
        task_id=task_id,
        name=name,
        node_type=str(payload.get("node_type", "leaf")),
        depends_on=_coerce_str_tuple(payload.get("depends_on")),
        children=_coerce_str_tuple(payload.get("children")),
        branch_scope=branch_scope,
    )


def _normalize_contracts(contracts: Sequence[Any]) -> dict[str, tuple[str, ...]]:
    normalized: dict[str, tuple[str, ...]] = {}
    for contract in contracts:
        payload = _dump_model(contract)
        if not isinstance(payload, Mapping):
            continue
        task_id = payload.get("task_id")
        if not isinstance(task_id, str):
            continue
        scope = payload.get("filesystem_scope")
        if isinstance(scope, Mapping):
            normalized[task_id] = _coerce_path_tuple(scope.get("owned_paths"))
            continue
        normalized[task_id] = _coerce_path_tuple(payload.get("owned_paths"))
    return normalized


def _normalize_execution_reports(reports: Sequence[Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for report in reports:
        payload = _dump_model(report)
        if not isinstance(payload, Mapping):
            continue
        task_id = payload.get("task_id")
        if not isinstance(task_id, str):
            continue
        normalized[task_id] = _status_label(payload.get("status"))
    return normalized


def _normalize_branch_reports(reports: Sequence[Any]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for report in reports:
        payload = _dump_model(report)
        if not isinstance(payload, Mapping):
            continue
        task_id = payload.get("branch_task_id")
        if not isinstance(task_id, str):
            continue
        normalized[task_id] = _status_label(payload.get("status"))
    return normalized


def _status_label(raw_status: Any) -> str:
    value = str(raw_status or "").strip().lower()
    if value in {"pass", "passed", "succeeded", "success", "ok"}:
        return "PASS"
    if value in {"running", "active", "in_progress", "in-progress"}:
        return "RUNNING"
    if value in {"fail", "failed", "error"}:
        return "FAIL"
    return "PENDING"


def _format_paths(paths: tuple[str, ...]) -> str:
    if not paths:
        return ""
    rendered = [_shorten_path(path) for path in paths if path]
    if len(rendered) > 2:
        head = ", ".join(rendered[:2])
        return f"{head} +{len(rendered) - 2}"
    return ", ".join(rendered)


def _shorten_path(path: str) -> str:
    normalized = path.strip()
    trailing_slash = "/" if normalized.endswith("/") else ""
    normalized = normalized.strip("/")
    if normalized.startswith("src/codemesh/"):
        normalized = normalized.removeprefix("src/codemesh/")
    parts = normalized.split("/")
    if len(parts) > 3:
        normalized = "/".join(parts[-3:])
    return normalized + trailing_slash


def _coerce_str_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return tuple(str(item) for item in value if str(item))
    return ()


def _coerce_path_tuple(value: Any) -> tuple[str, ...]:
    return _coerce_str_tuple(value)


def _dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value
