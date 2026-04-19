from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _default_runtime_decision_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEMESH_USE_LLM_DECISION", "false")
    monkeypatch.setenv("CODEMESH_USE_LLM_ARCHITECTURE", "false")
    monkeypatch.setenv("CODEMESH_USE_REAL_EXECUTION", "false")
