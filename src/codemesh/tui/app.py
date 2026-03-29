# mypy: ignore-errors

from __future__ import annotations

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Header, Input, Static

from .presenter import CodeMeshTuiPresenter, TuiCommandResult


class CodeMeshTextualApp(App[None]):
    CSS = """
    Screen {
        layout: vertical;
    }

    #content {
        height: 1fr;
    }

    #sidebar-pane, #main-pane, #output-pane, #action-pane {
        border: round $primary;
        padding: 1;
    }

    #sidebar-pane {
        width: 1fr;
    }

    #main-pane {
        width: 2fr;
    }

    #action-pane {
        width: 1fr;
    }

    #bottom {
        height: 18;
    }

    #action-buttons {
        height: auto;
    }

    Button {
        margin-right: 1;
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

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="content"):
            yield Static(id="sidebar-pane")
            yield Static(id="main-pane")
            yield Static(id="action-pane")
        with Vertical(id="bottom"):
            yield Static(id="output-pane")
            with Horizontal(id="action-buttons"):
                yield Button("Status", id="action-status")
                yield Button("Next", id="action-next")
                yield Button("Inspect Brief", id="action-inspect-brief")
                yield Button("Main Focus", id="action-inspect-gate")
                yield Button("Proposal", id="action-inspect-proposals")
                yield Button("Repo QA", id="action-inspect-repository-qa")
                yield Button("Workspaces", id="action-inspect-workspaces")
                yield Button("Inspect Traces", id="action-inspect-traces")
                yield Button("Trace Tree", id="action-inspect-trace-tree")
                yield Button("Recover", id="action-workspace-recovery")
                yield Button("Approve", id="action-approve")
                yield Button("Revise", id="action-revise")
                yield Button("Reject", id="action-reject")
                yield Button("Watch", id="action-watch")
                yield Button("Back", id="action-back")
                yield Button("Help", id="action-help")
                yield Button("Quit", id="action-quit")
            yield Input(
                placeholder=(
                    "输入命令，例如 inspect repository-qa / inspect operation-trace "
                    "<trace_id> / recover-workspace <task_id> retry"
                ),
                id="command-input",
            )
        yield Footer()

    def on_mount(self) -> None:
        self._refresh_view(
            output=(
                "Textual TUI started. Use buttons or the command bar. "
                "Workspace recovery follows "
                "recover-workspace <task_id> <retry|cleanup> [comments...]."
            )
        )

    def action_refresh_view(self) -> None:
        self._refresh_view(output="view refreshed")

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

    def _apply_command_result(self, result: TuiCommandResult) -> None:
        self._refresh_view(output=result.output)
        if result.exit_requested:
            self.exit()

    def _refresh_view(self, *, output: str) -> None:
        view = self._presenter.build_view()
        self.title = f"CodeMesh TUI - {view.mission_id}"
        self.sub_title = (
            f"phase={view.phase} status={view.status} gate={view.current_gate or 'none'}"
        )
        self.query_one("#sidebar-pane", Static).update(view.sidebar_text)
        self.query_one("#main-pane", Static).update(f"{view.main_title}\n\n{view.main_text}")
        self.query_one("#action-pane", Static).update(view.actions_text)
        self.query_one("#output-pane", Static).update(output)

    def _command_for_button(self, button_id: str | None) -> str | None:
        return self._presenter.command_for_button(button_id)


__all__ = ["CodeMeshTextualApp"]
