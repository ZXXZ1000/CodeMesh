# mypy: ignore-errors

from __future__ import annotations

import json

from pydantic import BaseModel
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Header, Input, Static

from .presenter import CodeMeshTuiPresenter, TuiCommandResult


class CodeMeshTextualApp(App[None]):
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

    #content {
        height: 1fr;
    }

    #sidebar-pane, #main-pane, #output-pane, #action-pane {
        border: round $primary;
        padding: 1;
        overflow-y: auto;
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

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="content"):
            with VerticalScroll(id="sidebar-pane"):
                yield Static("📊 任务状态 (Mission Status)", classes="panel-title")
                yield Static(id="sidebar-content")
            with VerticalScroll(id="main-pane"):
                yield Static("📝 主要内容 (Main Content)", classes="panel-title")
                yield Static(id="main-content")
            with VerticalScroll(id="action-pane"):
                yield Static("🎯 快捷操作 (Quick Actions)", classes="panel-title")
                yield Static(id="action-content")
        with Vertical(id="bottom"):
            with VerticalScroll(id="output-pane"):
                yield Static("💬 命令输出 (Command Output)", classes="panel-title")
                yield Static(id="output-content")
            with Horizontal(id="action-buttons"):
                yield Button("📊 状态", id="action-status")
                yield Button("➡️ 下一步", id="action-next")
                yield Button("📄 Brief", id="action-inspect-brief")
                yield Button("🚪 Gate", id="action-inspect-gate")
                yield Button("📋 方案", id="action-inspect-proposals")
                yield Button("✅ QA", id="action-inspect-repository-qa")
                yield Button("📁 工作区", id="action-inspect-workspaces")
                yield Button("🔍 Traces", id="action-inspect-traces")
                yield Button("🌲 Trace树", id="action-inspect-trace-tree")
                yield Button("🔧 恢复", id="action-workspace-recovery")
                yield Button("✅ 批准", id="action-approve")
                yield Button("✏️ 修改", id="action-revise")
                yield Button("❌ 拒绝", id="action-reject")
                yield Button("👁️ 监控", id="action-watch")
                yield Button("⚡ 干预", id="action-intervene")
                yield Button("⬅️ 返回", id="action-back")
                yield Button("❓ 帮助", id="action-help")
                yield Button("🚪 退出", id="action-quit")
            yield Input(
                placeholder="输入命令，例如: status / inspect brief / approve",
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
        self.query_one("#sidebar-content", Static).update(view.sidebar_text)

        # Format main content for human readability
        main_content = self._format_main_content(view.main_title, view.main_text)
        self.query_one("#main-content", Static).update(main_content)

        self.query_one("#action-content", Static).update(view.actions_text)
        self.query_one("#output-content", Static).update(output)
        self._update_button_visibility(view.phase)

    def _format_main_content(self, title: str, content: object) -> str:
        """Format content for human readability instead of raw JSON."""

        formatted_title = f"[bold cyan]{title}[/bold cyan]\n{'=' * len(title)}\n\n"

        # If it's a string (like markdown), return as-is
        if isinstance(content, str):
            return formatted_title + content

        # If it's a Pydantic model or dict, format nicely
        if isinstance(content, BaseModel):
            data = content.model_dump(mode="json")
        elif isinstance(content, dict):
            data = content
        else:
            return formatted_title + str(content)

        # Format key sections with headers
        formatted_lines = []
        for key, value in data.items():
            # Convert snake_case to Title Case
            display_key = key.replace("_", " ").title()
            formatted_lines.append(f"[bold yellow]{display_key}:[/bold yellow]")

            if isinstance(value, list):
                for item in value:
                    formatted_lines.append(f"  • {item}")
            elif isinstance(value, dict):
                formatted_lines.append(json.dumps(value, indent=2, ensure_ascii=False))
            else:
                formatted_lines.append(f"  {value}")
            formatted_lines.append("")

        return formatted_title + "\n".join(formatted_lines)

    def _command_for_button(self, button_id: str | None) -> str | None:
        return self._presenter.command_for_button(button_id)

    def _update_button_visibility(self, phase: object) -> None:
        visible_button_ids = self._visible_button_ids_for_phase(phase)
        for button in self.query("#action-buttons Button"):
            button.display = visible_button_ids is None or button.id in visible_button_ids

    def _visible_button_ids_for_phase(self, phase: object) -> frozenset[str] | None:
        phase_value = str(phase)
        if phase_value in {"gate_a_pending", "gate_b_pending"}:
            return self._GATE_BUTTON_IDS
        if phase_value == "executing":
            return self._EXECUTING_BUTTON_IDS
        return None


__all__ = ["CodeMeshTextualApp"]
