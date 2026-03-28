from __future__ import annotations

from codemesh.app import CodeMeshRuntime

from .presenter import CodeMeshTuiPresenter, TuiCommandResult, TuiViewModel


def launch_tui_session(*, runtime: CodeMeshRuntime, mission_id: str) -> int:
    try:
        from .app import CodeMeshTextualApp
    except ImportError as exc:  # pragma: no cover - exercised only when textual is missing
        raise RuntimeError(
            "Textual is not installed. Reinstall CodeMesh with the updated dependencies "
            "or run `uv sync` in the project root."
        ) from exc
    presenter = CodeMeshTuiPresenter(runtime=runtime, mission_id=mission_id)
    app = CodeMeshTextualApp(presenter=presenter)
    app.run()
    return 0


__all__ = [
    "CodeMeshTuiPresenter",
    "TuiCommandResult",
    "TuiViewModel",
    "launch_tui_session",
]
