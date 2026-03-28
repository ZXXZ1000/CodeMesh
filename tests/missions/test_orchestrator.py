from __future__ import annotations

from codemesh.app import build_runtime
from codemesh.missions import MissionPhase


def test_mission_orchestrator_runs_minimal_flow() -> None:
    runtime = build_runtime()

    result = runtime.mission_orchestrator.run_minimal_flow("Build a user service")

    assert result.mission_snapshot.phase == MissionPhase.COMPLETED
    assert result.qa_report.status.value == "pass"
    assert result.execution_report.task_id == f"{result.mission_snapshot.mission_id}-T1"
    assert len(result.governance_summary.decisions) == 1
