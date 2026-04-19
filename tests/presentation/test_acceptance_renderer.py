from __future__ import annotations

import re

from codemesh.presentation import render_branch_acceptance
from codemesh.qa import CheckResult, CheckStatus


def test_render_branch_acceptance_renders_plain_pass_summary() -> None:
    rendered = render_branch_acceptance(
        "auth",
        subtask_statuses=(
            {"task_id": "T-1", "status": "pass"},
            {"task_id": "T-2", "status": "succeeded"},
            {"task_id": "T-3", "status": "ok"},
            {"task_id": "T-4", "status": "passed"},
        ),
        combined_test_result={"status": "pass", "passed_tests": 12, "total_tests": 12},
        cross_module_import_check={"status": "pass", "detail": "no violations"},
        domain_purity_check={"status": "pass", "detail": "domain stayed pure"},
        color=False,
    )

    assert rendered == "auth: ✅ PASS (4/4 tasks, 12/12 tests)"


def test_render_branch_acceptance_shows_violation_details_and_parses_pytest_counts() -> None:
    rendered = render_branch_acceptance(
        "auth",
        subtask_statuses=("pass", "pass", "fail", "pass"),
        combined_test_result=CheckResult(
            name="combined_tests",
            status=CheckStatus.FAIL,
            detail="command check failed with exit code 1",
            stdout="==================== 9 passed, 3 failed in 0.10s ====================",
        ),
        cross_module_import_check=CheckResult(
            name="cross_module_imports",
            status=CheckStatus.FAIL,
            detail="src/codemesh/auth/services/login.py -> codemesh.billing.api",
        ),
        domain_purity_check=CheckResult(
            name="domain_purity",
            status=CheckStatus.FAIL,
            detail="src/codemesh/auth/domain/service.py imported requests",
        ),
        color=False,
    )

    lines = rendered.splitlines()

    assert lines[0] == "auth: ❌ FAIL (3/4 tasks, 9/12 tests)"
    assert (
        lines[1]
        == "cross-module imports: src/codemesh/auth/services/login.py -> codemesh.billing.api"
    )
    assert lines[2] == "domain purity: src/codemesh/auth/domain/service.py imported requests"


def test_render_branch_acceptance_supports_colored_output() -> None:
    rendered = render_branch_acceptance(
        "auth",
        subtask_statuses=("pass", "pass"),
        combined_test_result={"status": "fail", "summary": "2 passed, 1 failed"},
        cross_module_import_check=None,
        domain_purity_check=None,
        color=True,
    )

    plain = re.sub(r"\x1b\[[0-9;]*m", "", rendered)

    assert "\x1b[" in rendered
    assert plain == "auth: ❌ FAIL (2/2 tasks, 2/3 tests)"
