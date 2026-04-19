from __future__ import annotations

from codemesh.execution import write_task_patch


def test_write_task_patch_records_text_diff(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / "workspace"
    patch_root = tmp_path / "patches"
    (project_root / "src").mkdir(parents=True)
    (workspace_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("print('before')\n", encoding="utf-8")
    (workspace_root / "src" / "app.py").write_text("print('after')\n", encoding="utf-8")

    patch = write_task_patch(
        project_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
        mission_id="mission-1",
        task_id="task-1",
    )

    patch_text = patch.patch_path.read_text(encoding="utf-8")
    assert patch.changed_files == ("src/app.py",)
    assert patch.is_empty is False
    assert "---" in patch_text
    assert "+++ " in patch_text
    assert "-print('before')" in patch_text
    assert "+print('after')" in patch_text


def test_write_task_patch_limits_diff_to_tracked_scope(tmp_path) -> None:
    project_root = tmp_path / "project"
    workspace_root = tmp_path / "workspace"
    patch_root = tmp_path / "patches"
    (project_root / "src").mkdir(parents=True)
    (workspace_root / "src").mkdir(parents=True)
    (project_root / "src" / "app.py").write_text("print('before')\n", encoding="utf-8")
    (workspace_root / "src" / "app.py").write_text("print('after')\n", encoding="utf-8")
    (project_root / "src" / "service.py").write_text("VALUE = 1\n", encoding="utf-8")

    patch = write_task_patch(
        project_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
        mission_id="mission-1",
        task_id="task-1",
        tracked_paths=("src/app.py",),
    )

    patch_text = patch.patch_path.read_text(encoding="utf-8")
    assert patch.changed_files == ("src/app.py",)
    assert "src/service.py" not in patch_text
