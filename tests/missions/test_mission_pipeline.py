from __future__ import annotations

from codemesh.app import build_runtime
from codemesh.artifacts import ArtifactStore
from codemesh.decision import DecisionService
from codemesh.execution import ExecutionError, ExecutionService, ExecutionStatus, StubExecutor
from codemesh.governance import GovernanceService
from codemesh.missions import MissionPhase
from codemesh.missions.pipeline import MissionPipelineService
from codemesh.missions.service import MissionService
from codemesh.planning import PlanningService
from codemesh.qa import QAService


def test_mission_pipeline_runs_demo_flow_end_to_end() -> None:
    runtime = build_runtime(executor=StubExecutor())

    result = runtime.mission_pipeline.run_demo("Build a user service")

    assert result.mission.phase == MissionPhase.COMPLETED
    assert result.acceptance_summary.accepted is True
    assert result.qa_report.status.value == "pass"
    assert len(result.governance_summary.decisions) == 1


def test_mission_pipeline_keeps_failed_demo_in_executing_phase() -> None:
    pipeline = MissionPipelineService(
        artifact_store=ArtifactStore(),
        mission_service=MissionService(),
        decision_service=DecisionService(),
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        governance_service=GovernanceService(),
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            blocked_reason="manual input required",
        ),
    )

    result = pipeline.run_demo("Build a user service")

    assert result.mission.phase == MissionPhase.EXECUTING
    assert result.acceptance_summary.accepted is False
    assert result.qa_report.status.value == "blocked"
    assert result.governance_summary.decisions == ()


def test_mission_pipeline_opens_gate_c_when_unresolved_risks_exist() -> None:
    pipeline = MissionPipelineService(
        artifact_store=ArtifactStore(),
        mission_service=MissionService(),
        decision_service=DecisionService(),
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        governance_service=GovernanceService(),
        executor=StubExecutor(unresolved_risks=("duplicate test basenames",)),
    )

    result = pipeline.run_demo("Build a user service")

    assert result.mission.phase == MissionPhase.GOVERNING
    assert result.mission.current_gate.value == "gate_c"
    assert result.acceptance_summary.accepted is True
    assert len(result.governance_summary.proposals) == 1


def test_mission_pipeline_translates_executor_protocol_failure_into_blocked_result() -> None:
    class BrokenExecutor:
        def execute(self, request):
            raise ExecutionError("executor returned invalid JSON")

    pipeline = MissionPipelineService(
        artifact_store=ArtifactStore(),
        mission_service=MissionService(),
        decision_service=DecisionService(),
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        governance_service=GovernanceService(),
        executor=BrokenExecutor(),
    )

    result = pipeline.run_demo("Build a user service")

    assert result.mission.phase == MissionPhase.EXECUTING
    assert result.execution_report.status == ExecutionStatus.BLOCKED
    assert result.execution_report.retry_directive.value == "escalate"
    assert result.execution_report.blocked_reason == "executor returned invalid JSON"
    assert result.qa_report.status.value == "blocked"
