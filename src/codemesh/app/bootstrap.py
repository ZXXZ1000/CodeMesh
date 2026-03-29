from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from codemesh.artifacts import ArtifactStore
from codemesh.decision import DecisionService
from codemesh.execution import (
    CodexCliExecutor,
    CodexExecutor,
    CommandCodexExecutor,
    ExecutionService,
)
from codemesh.gates import GateService
from codemesh.governance import GovernanceService
from codemesh.missions import (
    MissionControlService,
    MissionOrchestrator,
    MissionPipelineService,
    MissionService,
    MissionStateRepository,
    MissionWorkflowService,
)
from codemesh.observability import (
    CompositeOperationExporter,
    JsonlOperationExporter,
    ObservabilityStore,
    OperationRecordExporter,
)
from codemesh.planning import PlanningService
from codemesh.qa import QAService, RepositoryCheckConfig


@dataclass(slots=True)
class CodeMeshRuntime:
    artifact_store: ArtifactStore
    default_executor: CodexExecutor | None
    decision_service: DecisionService
    execution_service: ExecutionService
    gate_service: GateService
    governance_service: GovernanceService
    mission_control_service: MissionControlService
    mission_service: MissionService
    mission_orchestrator: MissionOrchestrator
    mission_pipeline: MissionPipelineService
    observability_store: ObservabilityStore
    planning_service: PlanningService
    project_root: Path
    qa_service: QAService
    patch_root: Path | None
    state_repository: MissionStateRepository | None
    state_root: Path | None
    workspace_root: Path | None
    workflow_service: MissionWorkflowService


ExecutorProtocol = Literal["raw_request", "codemesh_v1"]


def build_runtime(
    *,
    project_root: str | Path | None = None,
    state_root: str | Path | None = None,
    executor: CodexExecutor | None = None,
    executor_command: tuple[str, ...] | None = None,
    executor_protocol: ExecutorProtocol = "raw_request",
    repository_check_config: RepositoryCheckConfig | None = None,
    operation_exporter: OperationRecordExporter | None = None,
) -> CodeMeshRuntime:
    resolved_project_root = Path(project_root or Path.cwd()).expanduser().resolve()
    resolved_state_root = (
        Path(state_root).expanduser().resolve()
        if state_root is not None
        else None
    )
    resolved_workspace_root = (
        resolved_state_root / "workspaces"
        if resolved_state_root is not None
        else None
    )
    resolved_patch_root = (
        resolved_state_root / "patches"
        if resolved_state_root is not None
        else None
    )
    artifact_store = ArtifactStore()
    decision_service = DecisionService()
    mission_service = MissionService()
    planning_service = PlanningService()
    execution_service = ExecutionService()
    default_executor = executor
    if default_executor is None and executor_command is not None:
        if executor_protocol == "codemesh_v1":
            default_executor = CodexCliExecutor(executor_command)
        else:
            default_executor = CommandCodexExecutor(executor_command)
    gate_service = GateService()
    governance_service = GovernanceService()
    jsonl_exporter = (
        JsonlOperationExporter(resolved_state_root / "missions")
        if resolved_state_root is not None
        else None
    )
    observability_exporter: OperationRecordExporter | None
    if jsonl_exporter is not None and operation_exporter is not None:
        observability_exporter = CompositeOperationExporter(
            (jsonl_exporter, operation_exporter)
        )
    else:
        observability_exporter = jsonl_exporter or operation_exporter
    observability_store = ObservabilityStore(exporter=observability_exporter)
    qa_service = QAService()
    state_repository = (
        MissionStateRepository(resolved_state_root)
        if resolved_state_root is not None
        else None
    )
    workflow_service = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=planning_service,
        execution_service=execution_service,
        qa_service=qa_service,
        observability_store=observability_store,
        codebase_root=resolved_project_root,
        workspace_root=resolved_workspace_root,
        patch_root=resolved_patch_root,
        repository_check_config=repository_check_config,
    )
    mission_orchestrator = MissionOrchestrator(
        artifact_store=artifact_store,
        mission_service=mission_service,
        decision_service=decision_service,
        planning_service=planning_service,
        governance_service=governance_service,
        workflow_service=workflow_service,
    )
    return CodeMeshRuntime(
        artifact_store=artifact_store,
        default_executor=default_executor,
        decision_service=decision_service,
        execution_service=execution_service,
        gate_service=gate_service,
        governance_service=governance_service,
        mission_control_service=MissionControlService(
            artifact_store=artifact_store,
            mission_service=mission_service,
            decision_service=decision_service,
            planning_service=planning_service,
            workflow_service=workflow_service,
            governance_service=governance_service,
            qa_service=qa_service,
            observability_store=observability_store,
            gate_service=gate_service,
            default_executor=default_executor,
            state_repository=state_repository,
            workspace_root=resolved_workspace_root,
            project_root=resolved_project_root,
        ),
        mission_service=mission_service,
        mission_orchestrator=mission_orchestrator,
        mission_pipeline=MissionPipelineService(
            artifact_store=artifact_store,
            mission_service=mission_service,
            decision_service=decision_service,
            planning_service=planning_service,
            execution_service=execution_service,
            qa_service=qa_service,
            governance_service=governance_service,
            project_root=resolved_project_root,
            workspace_root=resolved_workspace_root,
            patch_root=resolved_patch_root,
            executor=default_executor,
            repository_check_config=repository_check_config,
        ),
        observability_store=observability_store,
        patch_root=resolved_patch_root,
        planning_service=planning_service,
        project_root=resolved_project_root,
        qa_service=qa_service,
        state_repository=state_repository,
        state_root=resolved_state_root,
        workspace_root=resolved_workspace_root,
        workflow_service=workflow_service,
    )
