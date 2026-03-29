from __future__ import annotations

from codemesh.tui.app import CodeMeshTextualApp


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
