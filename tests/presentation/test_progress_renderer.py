from __future__ import annotations

import re

from codemesh.presentation import render_batch_progress, render_task_progress


def test_render_batch_progress_counts_only_succeeded_tasks() -> None:
    rendered = render_batch_progress(
        current_batch=1,
        total_batches=3,
        batch_tasks=(
            {"task_id": "T-auth-domain", "status": "succeeded"},
            {"task_id": "T-auth-api", "status": "failed"},
            {"task_id": "T-auth-ui", "status": "succeeded"},
        ),
    )

    assert rendered == "[Batch 1/3] 2/3 completed"


def test_render_task_progress_renders_plain_running_bar() -> None:
    rendered = render_task_progress(
        "T-auth-domain",
        "running",
        60,
        color=False,
    )

    assert rendered == "T-auth-domain ██████░░░░ 60% 执行中..."


def test_render_task_progress_renders_completed_without_explicit_percent() -> None:
    rendered = render_task_progress(
        "T-auth-qa",
        "succeeded",
        color=False,
    )

    assert rendered == "T-auth-qa ██████████ 已完成"


def test_render_task_progress_supports_colored_status_output() -> None:
    rendered = render_task_progress(
        "T-auth-ui",
        "failed",
        40,
        color=True,
    )
    plain = re.sub(r"\x1b\[[0-9;]*m", "", rendered)

    assert "\x1b[" in rendered
    assert plain == "T-auth-ui ████░░░░░░ 40% 执行失败"
