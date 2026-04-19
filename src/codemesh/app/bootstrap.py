from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from codemesh.architecture import ArchitectureService, LlmArchitectureStrategy
from codemesh.artifacts import ArtifactStore
from codemesh.decision import DecisionService, LlmDecisionStrategy
from codemesh.decision.service import ENV_USE_LLM_DECISION
from codemesh.execution import (
    CodexCliExecutor,
    CodexExecutor,
    CommandCodexExecutor,
    ExecutionService,
)
from codemesh.gates import GateService
from codemesh.governance import GovernanceService
from codemesh.llm import build_default_provider_chain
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
from codemesh.organization import OrganizationService
from codemesh.planning import PlanningService
from codemesh.qa import QAService, RepositoryCheckConfig


@dataclass(slots=True)
class CodeMeshRuntime:
    architecture_service: ArchitectureService
    artifact_store: ArtifactStore
    default_executor: CodexExecutor | None
    decision_service: DecisionService
    execution_mode: Literal["real", "disabled"]
    execution_service: ExecutionService
    gate_service: GateService
    governance_service: GovernanceService
    mission_control_service: MissionControlService
    mission_service: MissionService
    mission_orchestrator: MissionOrchestrator
    mission_pipeline: MissionPipelineService
    observability_store: ObservabilityStore
    organization_service: OrganizationService
    planning_service: PlanningService
    project_root: Path
    qa_service: QAService
    patch_root: Path | None
    state_repository: MissionStateRepository | None
    state_root: Path | None
    workspace_root: Path | None
    workflow_service: MissionWorkflowService


ExecutorProtocol = Literal["raw_request", "codemesh_v1"]
RuntimeDecisionMode = Literal["env", "llm", "rule"]
RuntimeArchitectureMode = Literal["env", "llm", "rule"]
RuntimeExecutionMode = Literal["env", "real", "disabled"]
ENV_USE_LLM_ARCHITECTURE = "CODEMESH_USE_LLM_ARCHITECTURE"
ENV_USE_REAL_EXECUTION = "CODEMESH_USE_REAL_EXECUTION"
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSY_VALUES = frozenset({"0", "false", "no", "off"})


def build_runtime(
    *,
    project_root: str | Path | None = None,
    state_root: str | Path | None = None,
    executor: CodexExecutor | None = None,
    executor_command: tuple[str, ...] | None = None,
    executor_protocol: ExecutorProtocol = "raw_request",
    decision_mode: RuntimeDecisionMode = "env",
    architecture_mode: RuntimeArchitectureMode = "env",
    execution_mode: RuntimeExecutionMode = "env",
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
    resolved_decision_mode = _resolve_runtime_decision_mode(
        decision_mode,
        environ=os.environ,
    )
    resolved_architecture_mode = _resolve_runtime_architecture_mode(
        architecture_mode,
        environ=os.environ,
    )
    resolved_execution_mode = _resolve_runtime_execution_mode(
        execution_mode,
        environ=os.environ,
    )
    provider_chain = (
        build_default_provider_chain()
        if resolved_decision_mode == "llm" or resolved_architecture_mode == "llm"
        else None
    )
    if resolved_decision_mode == "llm":
        assert provider_chain is not None
        decision_service = DecisionService(
            strategy=LlmDecisionStrategy(provider_chain),
            allow_rule_fallback=False,
        )
    else:
        decision_service = DecisionService()
    mission_service = MissionService()
    planning_service = PlanningService()
    if resolved_architecture_mode == "llm":
        assert provider_chain is not None
        architecture_service = ArchitectureService(
            planning_service,
            strategy=LlmArchitectureStrategy(
                provider_chain,
                planning_service=planning_service,
            ),
            allow_rule_fallback=False,
        )
    else:
        architecture_service = ArchitectureService(planning_service)
    execution_service = ExecutionService()
    default_executor = executor
    if default_executor is None and executor_command is not None:
        if executor_protocol == "codemesh_v1":
            default_executor = CodexCliExecutor(executor_command)
        else:
            default_executor = CommandCodexExecutor(executor_command)
    if default_executor is None and resolved_execution_mode == "real":
        default_executor = CodexCliExecutor(
            (sys.executable, "-m", "codemesh.execution.codex_adapter")
        )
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
    organization_service = OrganizationService()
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
        architecture_service=architecture_service,
        default_executor=default_executor,
        decision_service=decision_service,
        execution_mode=resolved_execution_mode,
        execution_service=execution_service,
        gate_service=gate_service,
        governance_service=governance_service,
        organization_service=organization_service,
        mission_control_service=MissionControlService(
            artifact_store=artifact_store,
            architecture_service=architecture_service,
            mission_service=mission_service,
            decision_service=decision_service,
            planning_service=planning_service,
            workflow_service=workflow_service,
            governance_service=governance_service,
            organization_service=organization_service,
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


def _resolve_runtime_decision_mode(
    decision_mode: RuntimeDecisionMode,
    *,
    environ: Mapping[str, str],
) -> Literal["llm", "rule"]:
    if decision_mode != "env":
        return decision_mode
    raw_value = environ.get(ENV_USE_LLM_DECISION, "").strip().lower()
    if raw_value in _FALSY_VALUES:
        return "rule"
    if raw_value in _TRUTHY_VALUES or not raw_value:
        return "llm"
    return "llm"


def _resolve_runtime_architecture_mode(
    architecture_mode: RuntimeArchitectureMode,
    *,
    environ: Mapping[str, str],
) -> Literal["llm", "rule"]:
    if architecture_mode != "env":
        return architecture_mode
    raw_value = environ.get(ENV_USE_LLM_ARCHITECTURE, "").strip().lower()
    if raw_value in _FALSY_VALUES:
        return "rule"
    if raw_value in _TRUTHY_VALUES or not raw_value:
        return "llm"
    return "llm"


def _resolve_runtime_execution_mode(
    execution_mode: RuntimeExecutionMode,
    *,
    environ: Mapping[str, str],
) -> Literal["real", "disabled"]:
    if execution_mode != "env":
        return execution_mode
    raw_value = environ.get(ENV_USE_REAL_EXECUTION, "").strip().lower()
    if raw_value in _FALSY_VALUES:
        return "disabled"
    if raw_value in _TRUTHY_VALUES or not raw_value:
        return "real"
    return "real"
