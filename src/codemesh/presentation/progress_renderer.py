from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Console
from rich.text import Text

_STATUS_STYLE_MAP = {
    "PENDING": "bright_black",
    "RUNNING": "yellow",
    "SUCCEEDED": "green",
    "FAILED": "red",
}

_STATUS_TEXT_MAP = {
    "PENDING": "等待中",
    "RUNNING": "执行中...",
    "SUCCEEDED": "已完成",
    "FAILED": "执行失败",
}


def render_batch_progress(
    current_batch: int,
    total_batches: int,
    batch_tasks: Sequence[Any],
) -> str:
    completed_count = sum(
        1
        for task in batch_tasks
        if _coerce_task_status(task) == "SUCCEEDED"
    )
    return (
        f"[Batch {current_batch}/{total_batches}] "
        f"{completed_count}/{len(batch_tasks)} completed"
    )


def render_task_progress(
    task_id: str,
    task_status: Any,
    progress_percent: int | None = None,
    *,
    color: bool = True,
    bar_width: int = 10,
) -> str:
    status = _status_label(task_status)
    percent = _normalize_percent(progress_percent)
    rendered_percent = percent if percent is not None else _default_percent(status)
    style = _STATUS_STYLE_MAP[status]

    line = Text()
    line.append(f"{task_id} ", style=style)
    line += _build_progress_bar(rendered_percent, width=bar_width, style=style)
    if percent is not None:
        line.append(f" {percent}%", style=style)
    line.append(f" {_STATUS_TEXT_MAP[status]}", style=style)
    return _render_text(line, color=color)


def _build_progress_bar(percent: int, *, width: int, style: str) -> Text:
    safe_width = max(width, 1)
    filled_slots = min((percent * safe_width) // 100, safe_width)
    bar = Text("█" * filled_slots, style=style)
    bar.append("░" * (safe_width - filled_slots), style="bright_black")
    return bar


def _coerce_task_status(task: Any) -> str:
    payload = _dump_model(task)
    if isinstance(payload, Mapping):
        return _status_label(payload.get("status"))
    return _status_label(payload)


def _status_label(raw_status: Any) -> str:
    value = str(raw_status or "").strip().lower()
    if value in {"succeeded", "success", "pass", "passed", "ok"}:
        return "SUCCEEDED"
    if value in {"running", "active", "in_progress", "in-progress"}:
        return "RUNNING"
    if value in {"failed", "fail", "error"}:
        return "FAILED"
    return "PENDING"


def _normalize_percent(progress_percent: int | None) -> int | None:
    if progress_percent is None:
        return None
    return max(0, min(progress_percent, 100))


def _default_percent(status: str) -> int:
    if status == "SUCCEEDED":
        return 100
    return 0


def _render_text(text: Text, *, color: bool) -> str:
    console = Console(
        record=True,
        width=max(len(text.plain) + 4, 40),
        force_terminal=color,
        color_system="truecolor" if color else None,
    )
    console.print(text, end="")
    return console.export_text(styles=color).rstrip()


def _dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value
