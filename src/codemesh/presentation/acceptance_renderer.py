from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rich.console import Console
from rich.text import Text

__all__ = ["render_branch_acceptance"]

_PASS_STYLE = "green"
_FAIL_STYLE = "red"
_STATUS_PASS_VALUES = {"pass", "passed", "succeeded", "success", "ok"}
_STATUS_FAIL_VALUES = {
    "fail",
    "failed",
    "error",
    "blocked",
    "pending",
    "running",
    "active",
    "in_progress",
    "in-progress",
}
_TEST_COUNT_PATTERN = re.compile(
    r"(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _CountSummary:
    passed: int
    total: int
    accepted: bool


@dataclass(frozen=True, slots=True)
class _CheckSummary:
    accepted: bool
    detail: str | None = None


def render_branch_acceptance(
    branch_name: str,
    subtask_statuses: Sequence[Any],
    combined_test_result: Any,
    cross_module_import_check: Any,
    domain_purity_check: Any,
    *,
    color: bool = True,
) -> str:
    task_summary = _summarize_task_statuses(subtask_statuses)
    test_summary = _summarize_test_result(combined_test_result)
    cross_module_summary = _summarize_check(cross_module_import_check)
    domain_purity_summary = _summarize_check(domain_purity_check)

    accepted = (
        task_summary.accepted
        and test_summary.accepted
        and cross_module_summary.accepted
        and domain_purity_summary.accepted
    )
    status_text = "PASS" if accepted else "FAIL"
    marker = "✅" if accepted else "❌"
    status_style = _PASS_STYLE if accepted else _FAIL_STYLE

    header = Text()
    header.append(f"{branch_name}: ")
    header.append(f"{marker} {status_text}", style=status_style)
    header.append(
        " "
        f"({task_summary.passed}/{task_summary.total} tasks, "
        f"{test_summary.passed}/{test_summary.total} tests)"
    )

    lines = [header]
    if cross_module_summary.detail:
        lines.append(_build_detail_line("cross-module imports", cross_module_summary.detail))
    if domain_purity_summary.detail:
        lines.append(_build_detail_line("domain purity", domain_purity_summary.detail))
    return _render_lines(lines, color=color)


def _summarize_task_statuses(subtask_statuses: Sequence[Any]) -> _CountSummary:
    total = len(subtask_statuses)
    passed = sum(1 for status in subtask_statuses if _coerce_status(status) == "PASS")
    return _CountSummary(passed=passed, total=total, accepted=passed == total)


def _summarize_test_result(result: Any) -> _CountSummary:
    passed, total = _extract_test_counts(result)
    status = _coerce_status(result)
    accepted = passed == total if status is None else status == "PASS"
    return _CountSummary(passed=passed, total=total, accepted=accepted)


def _summarize_check(result: Any) -> _CheckSummary:
    if result is None:
        return _CheckSummary(accepted=True)

    payload = _dump_model(result)
    if isinstance(payload, Sequence) and not isinstance(payload, str | bytes | bytearray):
        violations = tuple(_clean_text(item) for item in payload)
        violations = tuple(item for item in violations if item)
        if not violations:
            return _CheckSummary(accepted=True)
        return _CheckSummary(accepted=False, detail=", ".join(violations))

    status = _coerce_status(payload)
    detail = _extract_detail(payload)
    if status is None:
        violations = _extract_violations(payload)
        if not violations:
            return _CheckSummary(accepted=True)
        return _CheckSummary(accepted=False, detail=", ".join(violations))
    if status == "PASS":
        return _CheckSummary(accepted=True)
    return _CheckSummary(accepted=False, detail=detail or "check failed")


def _extract_test_counts(result: Any) -> tuple[int, int]:
    payload = _dump_model(result)
    if isinstance(payload, Mapping):
        for passed_key, total_key in (
            ("passed_tests", "total_tests"),
            ("passed", "total"),
            ("passed_count", "total_count"),
            ("tests_passed", "tests_total"),
        ):
            passed = payload.get(passed_key)
            total = payload.get(total_key)
            if isinstance(passed, int) and isinstance(total, int):
                return passed, total

    parsed_counts = _parse_test_counts(_join_text_parts(_text_parts(payload)))
    if parsed_counts is not None:
        return parsed_counts
    return 0, 0


def _parse_test_counts(text: str) -> tuple[int, int] | None:
    if not text:
        return None

    counts: dict[str, int] = {}
    for count_text, label in _TEST_COUNT_PATTERN.findall(text):
        key = label.lower()
        if key == "error":
            key = "errors"
        counts[key] = counts.get(key, 0) + int(count_text)

    if not counts:
        return None

    passed = counts.get("passed", 0) + counts.get("xpassed", 0)
    total = sum(counts.values())
    return passed, total


def _build_detail_line(label: str, detail: str) -> Text:
    line = Text()
    line.append(f"{label}: ", style=_FAIL_STYLE)
    line.append(detail, style=_FAIL_STYLE)
    return line


def _coerce_status(value: Any) -> str | None:
    payload = _dump_model(value)
    if isinstance(payload, Mapping):
        for key in ("status", "qa_status", "task_status", "result"):
            status = _normalize_status(payload.get(key))
            if status is not None:
                return status
        return None
    return _normalize_status(payload)


def _normalize_status(value: Any) -> str | None:
    normalized = _clean_text(value).lower()
    if not normalized:
        return None
    if normalized in _STATUS_PASS_VALUES:
        return "PASS"
    if normalized in _STATUS_FAIL_VALUES:
        return "FAIL"
    return None


def _extract_detail(value: Any) -> str | None:
    payload = _dump_model(value)
    if isinstance(payload, Mapping):
        for key in ("detail", "summary", "stderr", "stdout", "message"):
            text = _clean_text(payload.get(key))
            if text:
                return text
        return None
    text = _clean_text(payload)
    return text or None


def _extract_violations(value: Any) -> tuple[str, ...]:
    payload = _dump_model(value)
    if isinstance(payload, Mapping):
        for key in ("violations", "offenders", "paths"):
            raw = payload.get(key)
            if not isinstance(raw, Sequence) or isinstance(raw, str | bytes | bytearray):
                continue
            violations = tuple(_clean_text(item) for item in raw)
            violations = tuple(item for item in violations if item)
            if violations:
                return violations
    return ()


def _text_parts(value: Any) -> tuple[str, ...]:
    payload = _dump_model(value)
    if isinstance(payload, Mapping):
        return tuple(
            text
            for key in ("summary", "detail", "stdout", "stderr", "message")
            if (text := _clean_text(payload.get(key)))
        )
    text = _clean_text(payload)
    return (text,) if text else ()


def _join_text_parts(parts: Sequence[str]) -> str:
    return "\n".join(part for part in parts if part)


def _clean_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return str(value).strip() if value is not None else ""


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


def _dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value
