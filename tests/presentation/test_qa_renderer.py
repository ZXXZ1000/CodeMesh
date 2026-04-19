from __future__ import annotations

import re

from codemesh.presentation import render_repository_qa
from codemesh.qa import CheckResult, CheckStatus


def test_render_repository_qa_renders_plain_pass_summary() -> None:
    rendered = render_repository_qa(
        ruff_check=CheckResult(
            name="ruff_check",
            status=CheckStatus.PASS,
            detail="command check passed",
        ),
        mypy_check={"status": "pass", "detail": "command check passed"},
        file_length_violations=(),
        bare_except_violations=(),
        color=False,
    )

    assert rendered == "\n".join(
        (
            "Repository QA:",
            "  ruff check: ✅ PASS",
            "  mypy: ✅ PASS",
            "  文件长度: ✅ 0 violations",
            "  裸 except: ✅ 0 violations",
        )
    )


def test_render_repository_qa_marks_failures_and_violation_counts() -> None:
    rendered = render_repository_qa(
        ruff_check={"status": "fail", "detail": "lint errors found"},
        mypy_check=CheckResult(
            name="mypy",
            status=CheckStatus.FAIL,
            detail="command check failed with exit code 1",
        ),
        file_length_violations=("src/codemesh/a.py (2100 lines)", "src/codemesh/b.py (2200 lines)"),
        bare_except_violations=("src/codemesh/c.py:12",),
        color=False,
    )

    assert rendered == "\n".join(
        (
            "Repository QA:",
            "  ruff check: ❌ FAIL",
            "  mypy: ❌ FAIL",
            "  文件长度: ⚠ 2 violations",
            "  裸 except: ⚠ 1 violations",
        )
    )


def test_render_repository_qa_supports_colored_output() -> None:
    rendered = render_repository_qa(
        ruff_check="pass",
        mypy_check="fail",
        file_length_violations=("src/codemesh/module.py (2401 lines)",),
        bare_except_violations=(),
        color=True,
    )

    plain = re.sub(r"\x1b\[[0-9;]*m", "", rendered)

    assert "\x1b[" in rendered
    assert plain == "\n".join(
        (
            "Repository QA:",
            "  ruff check: ✅ PASS",
            "  mypy: ❌ FAIL",
            "  文件长度: ⚠ 1 violations",
            "  裸 except: ✅ 0 violations",
        )
    )
