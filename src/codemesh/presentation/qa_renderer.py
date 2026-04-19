from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Console
from rich.text import Text

__all__ = ["render_repository_qa"]

_PASS_STYLE = "green"
_FAIL_STYLE = "red"
_WARNING_STYLE = "yellow"
_PASS_VALUES = {"pass", "passed", "success", "succeeded", "ok"}
_FAIL_VALUES = {"fail", "failed", "error", "blocked", "pending", "running"}


def render_repository_qa(
    ruff_check: Any,
    mypy_check: Any,
    file_length_violations: Sequence[Any],
    bare_except_violations: Sequence[Any],
    *,
    color: bool = True,
) -> str:
    lines = [
        Text("Repository QA:"),
        _build_status_line("ruff check", ruff_check),
        _build_status_line("mypy", mypy_check),
        _build_violation_line("文件长度", file_length_violations),
        _build_violation_line("裸 except", bare_except_violations),
    ]
    return _render_lines(lines, color=color)


def _build_status_line(label: str, result: Any) -> Text:
    passed = _coerce_passed(result)
    marker = "✅" if passed else "❌"
    status_text = "PASS" if passed else "FAIL"
    style = _PASS_STYLE if passed else _FAIL_STYLE

    line = Text(f"  {label}: ")
    line.append(f"{marker} {status_text}", style=style)
    return line


def _build_violation_line(label: str, violations: Sequence[Any]) -> Text:
    violation_count = sum(1 for item in violations if _clean_text(item))
    marker = "✅" if violation_count == 0 else "⚠"
    style = _PASS_STYLE if violation_count == 0 else _WARNING_STYLE

    line = Text(f"  {label}: ")
    line.append(f"{marker} {violation_count} violations", style=style)
    return line


def _coerce_passed(value: Any) -> bool:
    payload = _dump_model(value)
    if isinstance(payload, Mapping):
        for key in ("status", "qa_status", "task_status", "result"):
            normalized = _normalize_status(payload.get(key))
            if normalized is not None:
                return normalized
        return False

    normalized = _normalize_status(payload)
    if normalized is not None:
        return normalized
    if isinstance(payload, bool):
        return payload
    return False


def _normalize_status(value: Any) -> bool | None:
    normalized = _clean_text(value).lower()
    if normalized in _PASS_VALUES:
        return True
    if normalized in _FAIL_VALUES:
        return False
    return None


def _render_lines(lines: Sequence[Text], *, color: bool) -> str:
    plain_width = max((len(line.plain) for line in lines), default=0)
    console = Console(
        record=True,
        width=max(plain_width + 4, 40),
        force_terminal=color,
        color_system="truecolor" if color else None,
    )
    for line in lines:
        console.print(line)
    return console.export_text(styles=color).rstrip()


def _clean_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return str(value).strip() if value is not None else ""


def _dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value
