from __future__ import annotations

from codemesh.presentation import render_task_tree


def test_render_task_tree_groups_branches_and_shows_status_details() -> None:
    rendered = render_task_tree(
        {
            "nodes": [
                {
                    "task_id": "B-1",
                    "name": "auth branch",
                    "node_type": "branch",
                    "children": ["T-1", "T-2"],
                    "branch_acceptance": {"scope": ["src/codemesh/auth/"]},
                },
                {
                    "task_id": "T-1",
                    "name": "bootstrap auth",
                    "node_type": "leaf",
                },
                {
                    "task_id": "T-2",
                    "name": "verify auth",
                    "node_type": "leaf",
                    "depends_on": ["T-1"],
                },
                {
                    "task_id": "T-3",
                    "name": "integrate API",
                    "node_type": "leaf",
                    "depends_on": ["B-1"],
                },
            ]
        },
        contracts=(
            {
                "task_id": "T-1",
                "filesystem_scope": {"owned_paths": ["src/codemesh/auth/domain/"]},
            },
            {
                "task_id": "T-2",
                "filesystem_scope": {"owned_paths": ["tests/auth/"]},
            },
            {
                "task_id": "T-3",
                "filesystem_scope": {"owned_paths": ["src/codemesh/api/"]},
            },
        ),
        execution_reports=(
            {"task_id": "T-1", "status": "succeeded"},
            {"task_id": "T-2", "status": "failed"},
            {"task_id": "T-3", "status": "running"},
        ),
        branch_acceptance_reports=(
            {"branch_task_id": "B-1", "status": "blocked"},
        ),
        color=False,
    )

    assert "Task Tree" in rendered
    assert "B-1 auth branch [PENDING]" in rendered
    assert "scope: auth/" in rendered
    assert "T-1 bootstrap auth [PASS]" in rendered
    assert "owned: auth/domain/" in rendered
    assert "T-2 verify auth [FAIL]" in rendered
    assert "depends: T-1" in rendered
    assert "T-3 integrate API [RUNNING]" in rendered
    assert "depends: B-1" in rendered


def test_render_task_tree_can_emit_colored_output() -> None:
    rendered = render_task_tree(
        {"task_id": "T-1", "title": "single task", "status": "succeeded"},
        execution_reports=({"task_id": "T-1", "status": "succeeded"},),
        color=True,
    )

    assert "\x1b[" in rendered
    assert "[PASS]" in rendered
