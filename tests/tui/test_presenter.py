from __future__ import annotations

from codemesh.app import build_runtime
from codemesh.tui import CodeMeshTuiPresenter


def test_tui_presenter_supports_status_inspect_and_approve_flow(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    initial_view = presenter.build_view()
    brief_result = presenter.run_command("inspect brief")
    gate_a_result = presenter.run_command("approve")
    status_result = presenter.run_command("status")

    assert initial_view.phase == "gate_a_pending"
    assert initial_view.main_title == "Gate Packet"
    assert '"artifact_type": "mission_brief"' in brief_result.output
    assert brief_result.view.main_title == "Mission Brief"
    assert gate_a_result.view.phase != "gate_a_pending"
    assert gate_a_result.view.status in {"active", "completed"}
    assert "phase:" in status_result.output
    assert "Status" in status_result.view.sidebar_text


def test_tui_presenter_watch_switches_main_panel_to_timeline_mode(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("watch")

    assert result.output == "timeline watch mode enabled"
    assert result.view.main_title == "Timeline Watch"
    assert "mission:created" in result.view.main_text


def test_tui_presenter_back_returns_to_default_main_panel(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_mission("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    presenter.run_command("watch")
    result = presenter.run_command("back")

    assert result.output == "main panel reset to default focus"
    assert result.view.main_title == "Gate Packet"


def test_tui_presenter_can_focus_operation_traces(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))
    record = runtime.mission_control_service.create_and_run("Build a user service")
    presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )

    result = presenter.run_command("inspect operations-traces")

    assert result.view.main_title == "Operation Traces"
    assert '"trace_id"' in result.view.main_text


def test_tui_presenter_supports_revise_and_reject_commands(tmp_path) -> None:
    project_root = tmp_path / "project"
    state_root = tmp_path / "state"
    project_root.mkdir()
    runtime = build_runtime(project_root=str(project_root), state_root=str(state_root))

    revise_record = runtime.mission_control_service.create_mission("Build a user service")
    revise_presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=revise_record.mission_snapshot.mission_id,
    )
    revise_result = revise_presenter.run_command("revise tighten module boundary")

    reject_record = runtime.mission_control_service.create_mission("Build a billing service")
    reject_presenter = CodeMeshTuiPresenter(
        runtime=runtime,
        mission_id=reject_record.mission_snapshot.mission_id,
    )
    reject_result = reject_presenter.run_command("reject not aligned")

    assert revise_result.view.current_gate == "gate_a"
    assert revise_result.view.phase == "gate_a_pending"
    assert reject_result.view.status == "rejected"
    assert reject_result.view.current_gate is None
