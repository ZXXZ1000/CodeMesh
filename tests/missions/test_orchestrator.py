from __future__ import annotations

from codemesh.app import build_runtime
from codemesh.execution import StubExecutor
from codemesh.missions import MissionPhase


def test_mission_orchestrator_runs_minimal_flow() -> None:
    runtime = build_runtime()

    result = runtime.mission_orchestrator.run_minimal_flow(
        "Build a user service",
        executor=StubExecutor(),
    )
    mission_id = result.mission_snapshot.mission_id
    goal_brief = runtime.artifact_store.get(f"goal_brief:{mission_id}").artifact.content
    product_execution_mapping = runtime.artifact_store.get(
        f"product_execution_mapping:{mission_id}"
    ).artifact.content

    assert result.mission_snapshot.phase == MissionPhase.COMPLETED
    assert result.qa_report.status.value == "pass"
    assert result.execution_report.task_id == f"{result.mission_snapshot.mission_id}-T1"
    assert len(result.governance_summary.decisions) == 1
    assert goal_brief["approved_product_modules"] == ("app", "api")
    assert goal_brief["execution_modules"] == ("app", "api")
    assert goal_brief["product_execution_mapping_ref"] == f"product_execution_mapping:{mission_id}"
    assert product_execution_mapping["artifact_type"] == "product_execution_mapping"
