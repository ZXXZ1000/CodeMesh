from __future__ import annotations

import asyncio

from codemesh.tui.app import CodeMeshTextualApp
from codemesh.tui.dashboard import (
    TuiDashboardView,
    TuiEvidenceItem,
    TuiMetricCard,
    TuiStageRailItem,
    TuiTimelineEntry,
)
from codemesh.tui.presenter import TuiCommandResult, TuiViewModel


class _ButtonPresenter:
    def __init__(self) -> None:
        self.calls: list[str | None] = []

    def command_for_button(self, button_id: str | None) -> str | None:
        self.calls.append(button_id)
        mapping = {
            "action-next": "next",
            "action-workspace-recovery": "recover-workspace T-3 retry",
            "action-inspect-trace-tree": "inspect operation-trace trace-1",
            "action-watch": "watch",
            "action-back": "back",
            "action-help": "help",
        }
        return mapping.get(button_id)


class _DashboardPresenter(_ButtonPresenter):
    @property
    def last_live_event(self) -> str:
        return "waiting for mission events"

    def build_view(self) -> TuiViewModel:
        return TuiViewModel(
            mission_id="mission-001",
            phase="executing",
            status="active",
            current_gate=None,
            dashboard=TuiDashboardView(
                mission_title="Upgrade the mission control desk",
                mission_subtitle="created 2026-04-21 21:00:00 | mission mission-001",
                live_status="waiting for mission events",
                metrics=(
                    TuiMetricCard("Progress", "33%"),
                    TuiMetricCard("Tasks", "3"),
                    TuiMetricCard("Completed", "1"),
                    TuiMetricCard("Running", "1"),
                    TuiMetricCard("Blocked", "1"),
                ),
                stages=(
                    TuiStageRailItem("S1", "Product Convergence", "completed"),
                    TuiStageRailItem("S4", "Execution & Verification", "running", active=True),
                ),
                current_stage_title="S4 Execution & Verification",
                current_stage_status="running",
                current_stage_summary="Execute leaf work and keep evidence visible.",
                artifact_title="Task Tree",
                artifact_subtitle="main artifact art-task-tree",
                artifact_body="Task Tree\n- T-1 done\n- T-3 blocked",
                goal_brief_text="commander_intent: keep the mission desk explicit.",
                task_tree_text="Task Tree\n- T-1 done\n- T-3 blocked",
                timeline=(
                    TuiTimelineEntry("21:00:00", "mission:created", "state updated"),
                ),
                evidence=(
                    TuiEvidenceItem("Execution", "1/3"),
                ),
                blockers=("T-3: blocked",),
                next_action="inspect task_tree - review the active branch",
                system_status="integrity=warning | reviews=blocked",
                quick_actions=("inspect task_tree", "inspect repository-qa"),
            ),
            sidebar_text="Status",
            main_title="Task Tree",
            main_text="Task Tree",
            actions_text="inspect task_tree",
        )

    async def receive_next_event(self, *, timeout: float = 1.0):
        del timeout
        return None

    def run_command(self, command: str) -> TuiCommandResult:
        return TuiCommandResult(command=command, output="ok", view=self.build_view())

    def close(self) -> None:
        return None


def test_textual_app_button_mapping_uses_presenter_commands() -> None:
    presenter = _ButtonPresenter()
    app = CodeMeshTextualApp(presenter=presenter)

    assert app._command_for_button("action-next") == "next"
    assert app._command_for_button("action-workspace-recovery") == "recover-workspace T-3 retry"
    assert app._command_for_button("action-inspect-trace-tree") == "inspect operation-trace trace-1"
    assert app._command_for_button("action-watch") == "watch"
    assert app._command_for_button("action-back") == "back"
    assert app._command_for_button("action-help") == "help"
    assert presenter.calls == [
        "action-next",
        "action-workspace-recovery",
        "action-inspect-trace-tree",
        "action-watch",
        "action-back",
        "action-help",
    ]


def test_textual_app_mounts_dashboard_layout() -> None:
    presenter = _DashboardPresenter()
    app = CodeMeshTextualApp(presenter=presenter)

    async def _exercise() -> None:
        async with app.run_test() as pilot:
            await pilot.pause()
            mission_content = str(app.query_one("#mission-card-content").renderable)
            pipeline_content = str(app.query_one("#pipeline-content").renderable)
            artifact_content = str(app.query_one("#artifact-content").renderable)
            assert "Upgrade the mission control desk" in mission_content
            assert "S4 Execution & Verification" in pipeline_content
            assert "Task Tree" in artifact_content

    asyncio.run(_exercise())
