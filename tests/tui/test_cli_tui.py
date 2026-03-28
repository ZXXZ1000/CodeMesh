from __future__ import annotations

from pathlib import Path

from codemesh.api import cli


def test_cli_tui_start_launches_textual_entry(monkeypatch, tmp_path) -> None:
    launched: dict[str, str] = {}
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()

    def fake_launch(runtime, mission_id: str) -> int:
        launched["mission_id"] = mission_id
        launched["project_root"] = str(runtime.project_root)
        launched["state_root"] = str(runtime.state_root)
        return 0

    monkeypatch.setattr(cli, "_launch_textual_ui", fake_launch)

    exit_code = cli.main(
        [
            "tui",
            "start",
            "Build a user service",
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )

    assert exit_code == 0
    assert launched["mission_id"].startswith("mission-")
    assert launched["project_root"] == str(project_root.resolve())
    assert launched["state_root"] == str(Path(state_root).resolve())


def test_cli_tui_resume_launches_textual_entry(monkeypatch, tmp_path) -> None:
    launched: dict[str, str] = {}
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = cli._build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")

    def fake_launch(runtime, mission_id: str) -> int:
        launched["mission_id"] = mission_id
        launched["project_root"] = str(runtime.project_root)
        return 0

    monkeypatch.setattr(cli, "_launch_textual_ui", fake_launch)

    exit_code = cli.main(
        [
            "tui",
            "resume",
            record.mission_snapshot.mission_id,
            "--project-root",
            str(project_root),
            "--state-root",
            str(state_root),
        ]
    )

    assert exit_code == 0
    assert launched["mission_id"] == record.mission_snapshot.mission_id
    assert launched["project_root"] == str(project_root.resolve())
