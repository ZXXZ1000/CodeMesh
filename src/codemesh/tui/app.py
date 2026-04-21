# mypy: ignore-errors

from __future__ import annotations

import asyncio

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Footer, Header, Input, Static

from .dashboard import (
    TuiDashboardView,
    TuiEvidenceItem,
    TuiMetricCard,
    TuiTimelineEntry,
)
from .presenter import CodeMeshTuiPresenter, TuiCommandResult


class CodeMeshTextualApp(App[None]):
    class LiveMissionEvent(Message):
        def __init__(self, summary: str) -> None:
            super().__init__()
            self.summary = summary

    _INSPECT_BUTTON_IDS = frozenset(
        {
            "action-inspect-brief",
            "action-inspect-gate",
            "action-inspect-proposals",
            "action-inspect-repository-qa",
            "action-inspect-workspaces",
            "action-inspect-traces",
            "action-inspect-trace-tree",
        }
    )
    _GATE_BUTTON_IDS = frozenset(
        {"action-approve", "action-revise", "action-reject", *_INSPECT_BUTTON_IDS}
    )
    _EXECUTING_BUTTON_IDS = frozenset(
        {"action-watch", "action-intervene", *_INSPECT_BUTTON_IDS}
    )

    CSS = """
    Screen {
        layout: vertical;
    }

    #shell {
        height: 1fr;
    }

    #top-row {
        height: 8;
        margin-bottom: 1;
    }

    #mission-card {
        width: 3fr;
        border: round $primary;
        padding: 1 2;
    }

    #metrics-row {
        width: 2fr;
    }

    .metric-card {
        width: 1fr;
        border: round $panel;
        padding: 1;
        margin-left: 1;
    }

    #dashboard-row {
        height: 1fr;
        margin-bottom: 1;
    }

    #left-column {
        width: 26;
        margin-right: 1;
    }

    #center-column {
        width: 2fr;
        margin-right: 1;
    }

    #right-column {
        width: 1fr;
    }

    .pane {
        border: round $panel;
        padding: 1;
        margin-bottom: 1;
    }

    #stage-pane {
        height: 8;
    }

    #artifact-pane {
        height: 1fr;
    }

    #center-bottom {
        height: 18;
    }

    #goal-pane, #task-pane {
        width: 1fr;
    }

    #timeline-pane {
        height: 1fr;
    }

    #evidence-pane {
        height: 14;
    }

    #actions-pane {
        height: 12;
    }

    #status-row {
        height: 7;
        margin-bottom: 1;
    }

    #next-action-pane, #system-pane {
        width: 1fr;
    }

    #console-pane {
        height: 18;
    }

    #output-pane {
        height: 1fr;
        border: round $panel;
        padding: 1;
        margin-bottom: 1;
    }

    #action-buttons-top, #action-buttons-bottom {
        height: auto;
    }

    Button {
        min-width: 12;
        margin-right: 1;
        margin-bottom: 1;
    }

    .panel-title {
        text-style: bold;
        color: $accent;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        ("ctrl+c", "quit", "Quit"),
        ("f5", "refresh_view", "Refresh"),
    ]

    def __init__(self, *, presenter: CodeMeshTuiPresenter) -> None:
        super().__init__()
        self._presenter = presenter
        self._output_lines: list[str] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="shell"):
            with Horizontal(id="top-row"):
                with Vertical(id="mission-card"):
                    yield Static("CodeMesh Mission Control", classes="panel-title")
                    yield Static(id="mission-card-content")
                with Horizontal(id="metrics-row"):
                    yield Static(id="metric-progress", classes="metric-card")
                    yield Static(id="metric-total", classes="metric-card")
                    yield Static(id="metric-completed", classes="metric-card")
                    yield Static(id="metric-running", classes="metric-card")
                    yield Static(id="metric-blocked", classes="metric-card")
            with Horizontal(id="dashboard-row"):
                with Vertical(id="left-column"):
                    with VerticalScroll(id="pipeline-pane", classes="pane"):
                        yield Static("Pipeline", classes="panel-title")
                        yield Static(id="pipeline-content")
                    with VerticalScroll(id="blockers-pane", classes="pane"):
                        yield Static("Blockers", classes="panel-title")
                        yield Static(id="blockers-content")
                with Vertical(id="center-column"):
                    with VerticalScroll(id="stage-pane", classes="pane"):
                        yield Static("Current Stage", classes="panel-title")
                        yield Static(id="stage-content")
                    with VerticalScroll(id="artifact-pane", classes="pane"):
                        yield Static("Primary Work", classes="panel-title")
                        yield Static(id="artifact-content")
                    with Horizontal(id="center-bottom"):
                        with VerticalScroll(id="goal-pane", classes="pane"):
                            yield Static("Goal Brief", classes="panel-title")
                            yield Static(id="goal-content")
                        with VerticalScroll(id="task-pane", classes="pane"):
                            yield Static("Task Tree", classes="panel-title")
                            yield Static(id="task-content")
                with Vertical(id="right-column"):
                    with VerticalScroll(id="timeline-pane", classes="pane"):
                        yield Static("Timeline", classes="panel-title")
                        yield Static(id="timeline-content")
                    with VerticalScroll(id="evidence-pane", classes="pane"):
                        yield Static("Evidence", classes="panel-title")
                        yield Static(id="evidence-content")
                    with VerticalScroll(id="actions-pane", classes="pane"):
                        yield Static("Quick Actions", classes="panel-title")
                        yield Static(id="actions-content")
            with Horizontal(id="status-row"):
                with VerticalScroll(id="next-action-pane", classes="pane"):
                    yield Static("Next Action", classes="panel-title")
                    yield Static(id="next-action-content")
                with VerticalScroll(id="system-pane", classes="pane"):
                    yield Static("System Status", classes="panel-title")
                    yield Static(id="system-content")
            with Vertical(id="console-pane"):
                with VerticalScroll(id="output-pane"):
                    yield Static("Mission Console", classes="panel-title")
                    yield Static(id="output-content")
                with Horizontal(id="action-buttons-top"):
                    yield Button("Status", id="action-status")
                    yield Button("Next", id="action-next")
                    yield Button("Artifact", id="action-inspect-brief")
                    yield Button("Gate", id="action-inspect-gate")
                    yield Button("Proposals", id="action-inspect-proposals")
                    yield Button("Trace", id="action-inspect-trace-tree")
                    yield Button("QA", id="action-inspect-repository-qa")
                    yield Button("Workspaces", id="action-inspect-workspaces")
                with Horizontal(id="action-buttons-bottom"):
                    yield Button("Timeline", id="action-watch")
                    yield Button("Recover", id="action-workspace-recovery")
                    yield Button("Approve", id="action-approve")
                    yield Button("Revise", id="action-revise")
                    yield Button("Reject", id="action-reject")
                    yield Button("Back", id="action-back")
                    yield Button("Help", id="action-help")
                    yield Button("Quit", id="action-quit")
                yield Input(
                    placeholder="status / inspect product-document / approve / watch",
                    id="command-input",
                )
        yield Footer()

    def on_mount(self) -> None:
        self._append_output(
            "Mission control started. Use buttons or the command bar. "
            "Live mission events will refresh this dashboard automatically."
        )
        self._refresh_view()
        self.run_worker(
            self._watch_live_events(),
            name="mission-events",
            group="mission-events",
            exclusive=True,
            thread=False,
        )

    def on_unmount(self) -> None:
        self._presenter.close()

    def action_refresh_view(self) -> None:
        self._append_output("manual refresh")
        self._refresh_view()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        result = self._presenter.run_command(event.value)
        event.input.value = ""
        self._apply_command_result(result)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        command = self._command_for_button(event.button.id)
        if command is None:
            return
        result = self._presenter.run_command(command)
        self._apply_command_result(result)

    def on_live_mission_event(self, message: LiveMissionEvent) -> None:
        self._append_output(f"[live] {message.summary}")
        self._refresh_view()

    async def _watch_live_events(self) -> None:
        while True:
            event = await self._presenter.receive_next_event(timeout=1.0)
            if event is None:
                await asyncio.sleep(0.2)
                continue
            self.post_message(self.LiveMissionEvent(self._presenter.last_live_event))

    def _apply_command_result(self, result: TuiCommandResult) -> None:
        command_label = result.command or "<empty>"
        self._append_output(f"$ {command_label}")
        self._append_output(str(result.output).strip() or "(no output)")
        self._refresh_view(view=result.view)
        if result.exit_requested:
            self.exit()

    def _refresh_view(self, *, view=None) -> None:
        view = view or self._presenter.build_view()
        dashboard = view.dashboard
        self.title = f"CodeMesh Mission Control - {view.mission_id}"
        self.sub_title = (
            f"phase={view.phase} status={view.status} gate={view.current_gate or 'none'}"
        )
        self.query_one("#mission-card-content", Static).update(
            self._render_mission_card(dashboard)
        )
        self.query_one("#metric-progress", Static).update(
            self._render_metric(dashboard.metrics, "Progress")
        )
        self.query_one("#metric-total", Static).update(
            self._render_metric(dashboard.metrics, "Tasks")
        )
        self.query_one("#metric-completed", Static).update(
            self._render_metric(dashboard.metrics, "Completed")
        )
        self.query_one("#metric-running", Static).update(
            self._render_metric(dashboard.metrics, "Running")
        )
        self.query_one("#metric-blocked", Static).update(
            self._render_metric(dashboard.metrics, "Blocked")
        )
        self.query_one("#pipeline-content", Static).update(
            self._render_pipeline(dashboard)
        )
        self.query_one("#blockers-content", Static).update(
            self._render_blockers(dashboard)
        )
        self.query_one("#stage-content", Static).update(
            self._render_stage(dashboard)
        )
        self.query_one("#artifact-content", Static).update(
            self._render_artifact(dashboard)
        )
        self.query_one("#goal-content", Static).update(
            dashboard.goal_brief_text or "Goal brief not available yet."
        )
        self.query_one("#task-content", Static).update(
            self._render_task_panel(dashboard)
        )
        self.query_one("#timeline-content", Static).update(
            self._render_timeline(dashboard.timeline)
        )
        self.query_one("#evidence-content", Static).update(
            self._render_evidence(dashboard.evidence)
        )
        self.query_one("#actions-content", Static).update(
            self._render_actions(dashboard)
        )
        self.query_one("#next-action-content", Static).update(
            dashboard.next_action or "No pending action."
        )
        self.query_one("#system-content", Static).update(
            dashboard.system_status or "System state unavailable."
        )
        self.query_one("#output-content", Static).update(self._render_output())
        self._update_button_visibility(view.phase)

    def _append_output(self, text: str) -> None:
        for line in text.splitlines() or ("",):
            self._output_lines.append(line)
        self._output_lines.append("")
        self._output_lines = self._output_lines[-120:]

    def _render_output(self) -> str:
        return "\n".join(self._output_lines).strip() or "No console output yet."

    @staticmethod
    def _render_mission_card(dashboard: TuiDashboardView) -> str:
        return (
            f"Mission: {dashboard.mission_title}\n"
            f"{dashboard.mission_subtitle}\n"
            f"Live: {dashboard.live_status}"
        )

    @staticmethod
    def _render_metric(
        metrics: tuple[TuiMetricCard, ...],
        label: str,
    ) -> str:
        metric = next((item for item in metrics if item.label == label), None)
        if metric is None:
            return f"{label}\n--"
        hint = f"\n{metric.hint}" if metric.hint else ""
        return f"{metric.label}\n{metric.value}{hint}"

    @staticmethod
    def _render_pipeline(dashboard: TuiDashboardView) -> str:
        lines: list[str] = []
        for item in dashboard.stages:
            marker = ">" if item.active else "-"
            line = f"{marker} {item.stage} {item.name} [{item.status}]"
            lines.append(line)
            if item.detail:
                lines.append(f"  {item.detail}")
        return "\n".join(lines) or "No stage data."

    @staticmethod
    def _render_blockers(dashboard: TuiDashboardView) -> str:
        return "\n".join(f"- {item}" for item in dashboard.blockers) or "- none"

    @staticmethod
    def _render_stage(dashboard: TuiDashboardView) -> str:
        return (
            f"{dashboard.current_stage_title}\n"
            f"status: {dashboard.current_stage_status}\n\n"
            f"{dashboard.current_stage_summary}"
        )

    @staticmethod
    def _render_artifact(dashboard: TuiDashboardView) -> str:
        lines = [dashboard.artifact_title]
        if dashboard.artifact_subtitle:
            lines.append(dashboard.artifact_subtitle)
        if dashboard.artifact_versions:
            version_text = " ".join(
                f"[{item.label}]" if item.current else item.label
                for item in dashboard.artifact_versions
            )
            lines.append(f"versions: {version_text}")
        if dashboard.artifact_notes:
            lines.append("")
            lines.extend(f"- {note}" for note in dashboard.artifact_notes)
        if dashboard.artifact_body:
            lines.append("")
            lines.append(dashboard.artifact_body)
        return "\n".join(lines)

    @staticmethod
    def _render_task_panel(dashboard: TuiDashboardView) -> str:
        lines = [dashboard.task_tree_text or "Task tree not available yet."]
        if dashboard.task_rows:
            lines.append("")
            lines.append("Current Tasks")
            for row in dashboard.task_rows:
                module = f" ({row.module})" if row.module else ""
                lines.append(f"- {row.task_id} {row.title}{module} [{row.status}]")
        return "\n".join(lines)

    @staticmethod
    def _render_timeline(entries: tuple[TuiTimelineEntry, ...]) -> str:
        if not entries:
            return "Timeline is empty."
        return "\n".join(
            f"{item.timestamp} {item.title}\n  {item.detail}"
            for item in entries
        )

    @staticmethod
    def _render_evidence(entries: tuple[TuiEvidenceItem, ...]) -> str:
        if not entries:
            return "No evidence summary."
        lines: list[str] = []
        for item in entries:
            lines.append(f"{item.label}: {item.value}")
            if item.detail:
                lines.append(f"  {item.detail}")
        return "\n".join(lines)

    @staticmethod
    def _render_actions(dashboard: TuiDashboardView) -> str:
        lines = [f"- {item}" for item in dashboard.quick_actions]
        lines.append("")
        lines.append("Use the command bar for deep inspect selectors.")
        return "\n".join(lines)

    def _command_for_button(self, button_id: str | None) -> str | None:
        return self._presenter.command_for_button(button_id)

    def _update_button_visibility(self, phase: object) -> None:
        visible_button_ids = self._visible_button_ids_for_phase(phase)
        buttons = list(self.query("#action-buttons-top Button"))
        buttons.extend(self.query("#action-buttons-bottom Button"))
        for button in buttons:
            button.display = visible_button_ids is None or button.id in visible_button_ids

    def _visible_button_ids_for_phase(self, phase: object) -> frozenset[str] | None:
        phase_value = str(phase)
        if phase_value in {"gate_a_pending", "gate_b_pending"}:
            return self._GATE_BUTTON_IDS
        if phase_value == "executing":
            return self._EXECUTING_BUTTON_IDS
        return None


__all__ = ["CodeMeshTextualApp"]
