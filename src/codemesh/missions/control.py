from __future__ import annotations

import json
from pathlib import Path

from codemesh.artifacts import ArtifactEnvelope, ArtifactNotFoundError, ArtifactStore
from codemesh.decision import (
    DecisionBundle,
    DecisionService,
    MissionBrief,
    OptionMemo,
    ViewpointCard,
)
from codemesh.execution import (
    WORKSPACE_TOMBSTONE_SUFFIX,
    CodexExecutor,
    ExecutionReport,
    ExecutionStatus,
    StubExecutor,
    WorkspaceLifecycleStatus,
    WorkspaceMergeBlockReason,
    WorkspaceRecoveryAction,
    WorkspaceRecoveryCommand,
    WorkspaceRecoveryError,
    execute_workspace_recovery_action,
    read_task_workspace_record,
)
from codemesh.gates import (
    CoverageStatus,
    DocumentationChecklistItem,
    DocumentationStatus,
    GateAction,
    GateAReviewPackage,
    GateBChecklist,
    GateBReviewPackage,
    GateCReviewPackage,
    GateDecision,
    GateName,
    GatePacket,
    GateService,
    RequirementCoverageItem,
    RiskAssessmentItem,
    RiskSeverity,
)
from codemesh.governance import GovernanceProposal, GovernanceService, GovernanceSummary
from codemesh.missions.events import MissionEvent, MissionEventStore, MissionEventSubscription
from codemesh.missions.models import (
    Mission,
    MissionArtifactRefs,
    MissionRecord,
    TaskInterventionRecord,
)
from codemesh.missions.orchestrator import MissionOrchestrator
from codemesh.missions.persistence import MissionStateRepository, PersistedMissionState
from codemesh.missions.runtime_health import (
    RuntimeHealthCheck,
    RuntimeHealthCheckStatus,
    RuntimeHealthReport,
    RuntimeHealthSeverity,
    aggregate_runtime_health_severity,
    build_runtime_health_guidance,
)
from codemesh.missions.runtime_layout import (
    RuntimeLayoutCategory,
    RuntimeLayoutEntry,
    RuntimeLayoutReport,
)
from codemesh.missions.service import MissionService
from codemesh.missions.workflow import MissionWorkflowService
from codemesh.observability import (
    ObservabilityStore,
    OperationDiagnosis,
    OperationMetricsSummary,
    OperationRecord,
    OperationStatus,
    TraceMetricsSummary,
    TraceTreeSummary,
)
from codemesh.planning import (
    PlanningService,
    PlanTemplate,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskTree,
)
from codemesh.qa import QAService
from codemesh.qa.models import (
    AcceptanceSummary,
    BranchAcceptanceReport,
    QAReport,
    QAStatus,
    RepositoryQAReport,
)
from codemesh.shared import StrictModel


class MissionControlError(RuntimeError):
    pass


class MissionNotFoundError(MissionControlError):
    pass


class MissionArtifactError(MissionControlError):
    pass


class MissionControlService:
    def __init__(
        self,
        *,
        artifact_store: ArtifactStore,
        mission_service: MissionService,
        decision_service: DecisionService,
        planning_service: PlanningService,
        workflow_service: MissionWorkflowService,
        governance_service: GovernanceService,
        qa_service: QAService,
        observability_store: ObservabilityStore | None = None,
        mission_orchestrator: MissionOrchestrator | None = None,
        gate_service: GateService | None = None,
        default_executor: CodexExecutor | None = None,
        state_repository: MissionStateRepository | None = None,
        workspace_root: str | Path | None = None,
        project_root: str | Path | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._mission_service = mission_service
        self._decision_service = decision_service
        self._planning_service = planning_service
        self._workflow_service = workflow_service
        self._governance_service = governance_service
        self._qa_service = qa_service
        self._observability_store = observability_store or ObservabilityStore()
        self._gate_service = gate_service or GateService()
        self._default_executor = default_executor
        self._mission_orchestrator = mission_orchestrator or MissionOrchestrator(
            artifact_store=artifact_store,
            mission_service=mission_service,
            decision_service=decision_service,
            planning_service=planning_service,
            governance_service=governance_service,
            workflow_service=workflow_service,
        )
        self._missions: dict[str, Mission] = {}
        self._records: dict[str, MissionRecord] = {}
        self._event_store = MissionEventStore()
        self._state_repository = state_repository
        self._workspace_root = (
            Path(workspace_root).expanduser().resolve()
            if workspace_root is not None
            else None
        )
        self._project_root = (
            Path(project_root).expanduser().resolve()
            if project_root is not None
            else None
        )
        self._restore_persisted_state()

    def create_and_run(
        self,
        raw_request: str,
        *,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        plan_template: PlanTemplate | str | None = None,
        executor: CodexExecutor | None = None,
    ) -> MissionRecord:
        record = self.create_mission(
            raw_request,
            module=module,
            modules=modules,
            plan_template=plan_template,
        )
        mission_id = record.mission_snapshot.mission_id
        record = self.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
            executor=executor,
            module=module,
            modules=modules,
        )
        if record.mission_snapshot.current_gate == GateName.GATE_B:
            record = self.decide_gate(
                mission_id,
                GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
                executor=executor,
            )
        if record.mission_snapshot.current_gate == GateName.GATE_C:
            for proposal in record.governance_summary.proposals:
                if proposal.status != "pending":
                    continue
                record = self.decide_proposal(
                    mission_id,
                    proposal.proposal_id,
                    action=GateAction.APPROVE,
                )
        return record.model_copy(deep=True)

    def create_mission(
        self,
        requirement: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        plan_template: PlanTemplate | str | None = None,
    ) -> MissionRecord:
        normalized_request = requirement.strip()
        if not normalized_request:
            raise MissionControlError("raw_request must not be empty")

        mission = self._mission_service.create_mission(normalized_request)
        mission = self._mission_service.start_deciding(mission)
        bundle = self._decision_service.build_bundle(normalized_request)
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
        requested_template = self._resolve_requested_plan_template(plan_template)
        mission = self._store_artifact(
            mission,
            "mission_brief",
            bundle.mission_brief,
            produced_by="strategist",
        )
        mission = self._store_viewpoint_cards(mission, bundle)
        mission = self._store_artifact(
            mission,
            "option_memo",
            bundle.option_memo,
            produced_by="decider",
        )
        mission = self._mission_service.open_gate(mission, GateName.GATE_A)

        record = MissionRecord(
            mission_snapshot=self._mission_service.snapshot(mission),
            raw_request=normalized_request,
            planning_modules=requested_modules,
            planning_template=requested_template,
            acceptance_summary=AcceptanceSummary(
                accepted=False,
                notes=("awaiting Gate A approval",),
            ),
            governance_summary=GovernanceSummary(),
            artifact_refs=MissionArtifactRefs(
                mission_brief_id=f"mission_brief:{mission.mission_id}",
                viewpoint_cards_id=f"viewpoint_cards:{mission.mission_id}",
                option_memo_id=f"option_memo:{mission.mission_id}",
            ),
        )
        self._missions[mission.mission_id] = mission
        self._records[mission.mission_id] = record
        self._record_event(
            mission.mission_id,
            "mission:created",
            {
                "requirement": normalized_request,
                "module": module,
                "modules": requested_modules,
                "plan_template": (
                    requested_template.value if requested_template is not None else None
                ),
            },
        )
        self._record_phase_changed(mission)
        self._record_event(
            mission.mission_id,
            "decision:converged",
            {"option_memo_ready": True},
        )
        self._record_event(
            mission.mission_id,
            "gate:pending",
            {"gate_id": GateName.GATE_A.value},
        )
        self._persist_mission_state(mission.mission_id)
        return record.model_copy(deep=True)

    def decide_gate(
        self,
        mission_id: str,
        decision: GateDecision,
        *,
        executor: CodexExecutor | None = None,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
    ) -> MissionRecord:
        previous_mission = self._get_mission_state(mission_id)
        mission = previous_mission
        mission = self._mission_service.apply_gate_decision(mission, decision)
        self._missions[mission_id] = mission
        self._record_event(
            mission_id,
            "gate:decided",
            {
                "gate_id": decision.gate.value,
                "action": decision.action.value,
                "comments": decision.comments,
                "decided_by": decision.decided_by,
            },
        )
        self._record_phase_changed(mission, previous_phase=previous_mission.phase.value)

        if decision.gate == GateName.GATE_A and decision.action == GateAction.REVISE:
            return self._rebuild_after_gate_a_revision(
                mission,
                decision=decision,
                module=module,
                modules=modules,
            )

        if decision.gate == GateName.GATE_A and decision.action == GateAction.APPROVE:
            return self._advance_after_gate_a(
                mission,
                executor=executor,
                module=module,
                modules=modules,
            )

        if decision.gate == GateName.GATE_B and decision.action == GateAction.APPROVE:
            return self._advance_after_gate_b(mission)

        existing = self.get_mission(mission_id)
        updated = existing.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
            }
        )
        self._records[mission_id] = updated
        self._persist_mission_state(mission_id)
        return updated.model_copy(deep=True)

    def get_timeline(self, mission_id: str) -> tuple[MissionEvent, ...]:
        self.get_mission(mission_id)
        return self._event_store.list_events(mission_id)

    def get_operations(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        status: OperationStatus | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> tuple[OperationRecord, ...]:
        self.get_mission(mission_id)
        return self._observability_store.list_records(
            mission_id,
            task_id=task_id,
            status=status,
            module=module,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
        )

    def get_operations_summary(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> OperationMetricsSummary:
        self.get_mission(mission_id)
        return self._observability_store.metrics_summary(
            mission_id,
            task_id=task_id,
            module=module,
            trace_id=trace_id,
        )

    def get_operations_diagnosis(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> OperationDiagnosis:
        summary = self.get_operations_summary(
            mission_id,
            task_id=task_id,
            module=module,
            trace_id=trace_id,
        )
        return summary.diagnosis.model_copy(deep=True)

    def get_runtime_health(self, mission_id: str) -> RuntimeHealthReport:
        mission = self._get_mission_state(mission_id)
        record = self.get_mission(mission_id)
        state_root = (
            self._state_repository.root_dir
            if self._state_repository is not None
            else None
        )
        state_json_path = (
            self._state_repository.mission_state_path(mission_id)
            if self._state_repository is not None
            else None
        )
        operations_jsonl_path = (
            self._state_repository.mission_operations_path(mission_id)
            if self._state_repository is not None
            else None
        )
        workspace_root = (
            self._workspace_root / mission_id
            if self._workspace_root is not None
            else None
        )
        patch_root = (
            self._state_repository.mission_patch_dir(mission_id)
            if self._state_repository is not None
            else None
        )

        checks = (
            self._runtime_check_state_repository(mission_id, state_json_path),
            self._runtime_check_state_snapshot(
                mission=mission,
                state_json_path=state_json_path,
            ),
            self._runtime_check_artifact_integrity(
                mission=mission,
                record=record,
            ),
            self._runtime_check_patch_integrity(
                mission_id=mission_id,
                patch_root=patch_root,
            ),
            self._runtime_check_workspace_lifecycle(
                mission_id=mission_id,
                workspace_root=workspace_root,
            ),
            self._runtime_check_operations_export(
                mission_id=mission_id,
                operations_jsonl_path=operations_jsonl_path,
            ),
        )
        severity = aggregate_runtime_health_severity(checks)
        primary_selector, suggested_selectors, suggested_queries = (
            build_runtime_health_guidance(severity)
        )
        summary = self._runtime_health_summary(severity, checks)
        return RuntimeHealthReport(
            mission_id=mission_id,
            severity=severity,
            summary=summary,
            project_root=(
                str(self._project_root)
                if self._project_root is not None
                else None
            ),
            state_root=str(state_root) if state_root is not None else None,
            state_json_path=(
                str(state_json_path)
                if state_json_path is not None
                else None
            ),
            operations_jsonl_path=(
                str(operations_jsonl_path)
                if operations_jsonl_path is not None
                else None
            ),
            workspace_root=str(workspace_root) if workspace_root is not None else None,
            patch_root=str(patch_root) if patch_root is not None else None,
            checks=checks,
            primary_inspect_selector=primary_selector,
            suggested_inspect_selectors=suggested_selectors,
            suggested_queries=suggested_queries,
        )

    def get_runtime_layout(self, mission_id: str) -> RuntimeLayoutReport:
        self.get_mission(mission_id)
        state_repository = self._state_repository
        state_root = state_repository.root_dir if state_repository is not None else None
        mission_dir = (
            state_repository.mission_dir(mission_id)
            if state_repository is not None
            else None
        )
        state_json_path = (
            state_repository.mission_state_path(mission_id)
            if state_repository is not None
            else None
        )
        operations_jsonl_path = (
            state_repository.mission_operations_path(mission_id)
            if state_repository is not None
            else None
        )
        patch_root = (
            state_repository.mission_patch_dir(mission_id)
            if state_repository is not None
            else None
        )
        workspace_root = (
            self._workspace_root / mission_id
            if self._workspace_root is not None
            else None
        )
        memory_root = state_root / "memory" if state_root is not None else None

        entries = (
            self._build_runtime_layout_entry(
                key="project_root",
                path=self._project_root,
                category=RuntimeLayoutCategory.WORKING_SET,
                role="目标工程目录；CodeMesh 在此目录执行任务写入。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="state_root",
                path=state_root,
                category=RuntimeLayoutCategory.WORKING_SET,
                role="CodeMesh 运行时状态根目录。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="mission_dir",
                path=mission_dir,
                category=RuntimeLayoutCategory.WORKING_SET,
                role="单 mission 的运行时目录容器。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="state_json",
                path=state_json_path,
                category=RuntimeLayoutCategory.SOURCE_OF_TRUTH,
                role="mission 恢复真相源（snapshot + artifacts + events + operations）。",
                required_for_resume=True,
            ),
            self._build_runtime_layout_entry(
                key="operations_jsonl",
                path=operations_jsonl_path,
                category=RuntimeLayoutCategory.EVIDENCE_LOG,
                role="观测导出日志；用于诊断与审计，不是恢复真相源。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="patch_root",
                path=patch_root,
                category=RuntimeLayoutCategory.DERIVED_ARTIFACT,
                role="任务 patch 派生产物目录。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="workspace_root",
                path=workspace_root,
                category=RuntimeLayoutCategory.WORKING_SET,
                role="任务隔离执行现场目录。",
                required_for_resume=False,
            ),
            self._build_runtime_layout_entry(
                key="memory_root",
                path=memory_root,
                category=RuntimeLayoutCategory.PLACEHOLDER,
                role="v3+ 预留跨 mission 记忆目录（当前不启用）。",
                required_for_resume=False,
            ),
        )
        return RuntimeLayoutReport(
            mission_id=mission_id,
            project_root=str(self._project_root) if self._project_root is not None else None,
            state_root=str(state_root) if state_root is not None else None,
            entries=entries,
        )

    def get_operation_traces(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
    ) -> tuple[TraceMetricsSummary, ...]:
        self.get_mission(mission_id)
        return self._observability_store.trace_summaries(
            mission_id,
            task_id=task_id,
            module=module,
        )

    def get_operation_trace_tree(
        self,
        mission_id: str,
        trace_id: str,
    ) -> TraceTreeSummary:
        self.get_mission(mission_id)
        trace_tree = self._observability_store.trace_tree(mission_id, trace_id)
        if trace_tree is None:
            raise MissionArtifactError(
                f"trace {trace_id!r} is not available for mission {mission_id!r}"
            )
        return trace_tree

    def subscribe_events(self, mission_id: str) -> MissionEventSubscription:
        self.get_mission(mission_id)
        return self._event_store.subscribe(mission_id)

    def get_gate_packet(self, mission_id: str, gate: GateName) -> GatePacket:
        mission = self._get_mission_state(mission_id)
        record = self.get_mission(mission_id)
        gate_snapshot = self._gate_service.snapshot_for_mission(
            gate=gate,
            current_gate=mission.current_gate,
            gate_history=mission.gate_history,
        )
        review_package = self._build_gate_review_package(mission_id, gate)
        return self._gate_service.build_packet(
            mission_id=mission_id,
            current_phase=mission.phase.value,
            current_gate=mission.current_gate,
            gate_snapshot=gate_snapshot,
            summary=self._build_gate_summary(mission, gate, gate_snapshot.status.value),
            artifact_refs=record.artifact_refs.model_dump(mode="python"),
            decision_history=tuple(
                decision for decision in mission.gate_history if decision.gate == gate
            ),
            review_package=review_package,
        )

    def list_missions(self) -> tuple[MissionRecord, ...]:
        ordered = sorted(
            self._records.values(),
            key=lambda record: (
                record.mission_snapshot.created_at,
                record.mission_snapshot.mission_id,
            ),
        )
        return tuple(record.model_copy(deep=True) for record in ordered)

    def delete_mission(self, mission_id: str) -> dict[str, object]:
        self.get_mission(mission_id)
        self._missions.pop(mission_id, None)
        self._records.pop(mission_id, None)
        self._event_store.clear_mission(mission_id)
        self._observability_store.clear_mission(mission_id)
        if self._state_repository is not None:
            self._state_repository.delete(mission_id)
        return {"mission_id": mission_id, "deleted": True}

    def get_mission(self, mission_id: str) -> MissionRecord:
        record = self._records.get(mission_id)
        if record is None:
            raise MissionNotFoundError(f"mission {mission_id!r} not found")
        return record.model_copy(deep=True)

    def get_brief(self, mission_id: str) -> MissionBrief:
        record = self.get_mission(mission_id)
        content = self._get_artifact_content(record.artifact_refs.mission_brief_id)
        return MissionBrief.model_validate(content)

    def get_cards(self, mission_id: str) -> tuple[ViewpointCard, ...]:
        record = self.get_mission(mission_id)
        content = self._get_artifact_content(record.artifact_refs.viewpoint_cards_id)
        cards = content.get("cards")
        if not isinstance(cards, list):
            raise MissionArtifactError(
                f"mission {mission_id!r} has invalid viewpoint_cards artifact"
            )
        return tuple(ViewpointCard.model_validate(card) for card in cards)

    def get_option_memo(self, mission_id: str) -> OptionMemo:
        record = self.get_mission(mission_id)
        content = self._get_artifact_content(record.artifact_refs.option_memo_id)
        return OptionMemo.model_validate(content)

    def get_acceptance(self, mission_id: str) -> AcceptanceSummary:
        return self.get_mission(mission_id).acceptance_summary

    def get_governance(self, mission_id: str) -> GovernanceSummary:
        return self.get_mission(mission_id).governance_summary

    def get_decision_log(self, mission_id: str) -> tuple[dict[str, object], ...]:
        return tuple(
            entry.model_dump(mode="python")
            for entry in self.get_governance(mission_id).decisions
        )

    def get_failure_registry(self, mission_id: str) -> tuple[dict[str, object], ...]:
        return tuple(
            entry.model_dump(mode="python")
            for entry in self.get_governance(mission_id).failures
        )

    def get_proposals(self, mission_id: str) -> tuple[GovernanceProposal, ...]:
        return self.get_governance(mission_id).proposals

    def get_artifact_refs(self, mission_id: str) -> MissionArtifactRefs:
        return self.get_mission(mission_id).artifact_refs.model_copy(deep=True)

    def get_task_tree(self, mission_id: str) -> TaskTree:
        record = self.get_mission(mission_id)
        content = self._get_artifact_content(record.artifact_refs.task_tree_id)
        return TaskTree.model_validate(content)

    def get_task_contracts(self, mission_id: str) -> tuple[TaskContract, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            TaskContract.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in record.artifact_refs.task_contract_ids
        )

    def get_execution_reports(self, mission_id: str) -> tuple[ExecutionReport, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            ExecutionReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in record.artifact_refs.execution_report_ids
        )

    def get_qa_reports(self, mission_id: str) -> tuple[QAReport, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            QAReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in record.artifact_refs.qa_report_ids
        )

    def get_branch_acceptance_reports(self, mission_id: str) -> tuple[BranchAcceptanceReport, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            BranchAcceptanceReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in record.artifact_refs.branch_acceptance_report_ids
        )

    def get_repository_qa_report(self, mission_id: str) -> RepositoryQAReport:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.repository_qa_report_id
        content = self._get_artifact_content(artifact_id)
        return RepositoryQAReport.model_validate(content)

    def get_task_interventions(self, mission_id: str) -> tuple[TaskInterventionRecord, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            intervention.model_copy(deep=True)
            for intervention in record.task_interventions
        )

    def get_patch(self, mission_id: str, task_id: str) -> dict[str, object]:
        for report in self.get_execution_reports(mission_id):
            if report.task_id != task_id:
                continue
            if report.patch_path is None:
                raise MissionArtifactError(
                    f"task {task_id!r} in mission {mission_id!r} has no patch artifact"
                )
            patch_path = Path(report.patch_path)
            if not patch_path.exists():
                raise MissionArtifactError(
                    f"patch artifact for task {task_id!r} in mission {mission_id!r} is missing"
                )
            return {
                "task_id": task_id,
                "patch_path": str(patch_path),
                "patch_empty": report.patch_empty,
                "patch_changed_files": report.patch_changed_files,
                "content": patch_path.read_text(encoding="utf-8"),
            }
        raise MissionArtifactError(f"task {task_id!r} not found in mission {mission_id!r}")

    def workspace_protocol_enabled(self) -> bool:
        return self._workspace_root is not None

    def list_task_workspaces(self, mission_id: str) -> tuple[dict[str, object], ...]:
        self.get_mission(mission_id)
        if self._workspace_root is None:
            return ()
        mission_workspace_root = self._workspace_root / mission_id
        if not mission_workspace_root.exists():
            return ()
        workspace_entries: dict[str, dict[str, object]] = {}
        for candidate in sorted(mission_workspace_root.iterdir()):
            if candidate.is_dir():
                payload = self._build_workspace_payload(candidate)
                workspace_entries[str(payload["task_id"])] = payload
                continue
            if not candidate.is_file() or not candidate.name.endswith(WORKSPACE_TOMBSTONE_SUFFIX):
                continue
            task_id = candidate.name.removesuffix(WORKSPACE_TOMBSTONE_SUFFIX)
            workspace_entries.setdefault(
                task_id,
                self._build_workspace_payload(mission_workspace_root / task_id),
            )
        return tuple(workspace_entries[task_id] for task_id in sorted(workspace_entries))

    def get_task_workspace(
        self,
        mission_id: str,
        task_id: str,
        *,
        include_finalized: bool = False,
    ) -> dict[str, object]:
        self.get_mission(mission_id)
        if self._workspace_root is None:
            raise MissionArtifactError("workspace protocol is not enabled for this runtime")
        workspace_path = (self._workspace_root / mission_id / task_id).resolve()
        if not workspace_path.exists() or not workspace_path.is_dir():
            metadata = read_task_workspace_record(workspace_path)
            if metadata and metadata.get("workspace_exists") is False:
                if include_finalized:
                    return self._build_workspace_payload(workspace_path)
                reason = metadata.get("finalized_reason")
                detail = f"; finalized_reason={reason}" if reason else ""
                raise MissionArtifactError(
                    f"workspace for task {task_id!r} in mission {mission_id!r} "
                    f"has already been cleaned{detail}"
                )
            raise MissionArtifactError(
                f"workspace for task {task_id!r} in mission {mission_id!r} is not available"
            )
        return self._build_workspace_payload(workspace_path)

    def recover_task_workspace(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: WorkspaceRecoveryCommand | str,
    ) -> dict[str, object]:
        self.get_mission(mission_id)
        if self._workspace_root is None:
            raise MissionArtifactError("workspace protocol is not enabled for this runtime")
        workspace_path = (self._workspace_root / mission_id / task_id).resolve()
        contract = self._get_task_contract(mission_id, task_id)
        try:
            execute_workspace_recovery_action(
                project_root=self._workflow_service.codebase_root,
                workspace_root=workspace_path,
                owned_paths=contract.filesystem_scope.owned_paths,
                action=action,
            )
        except WorkspaceRecoveryError as exc:
            self._record_workspace_recovery_state_if_available(mission_id, task_id)
            raise MissionControlError(str(exc)) from exc
        self._record_workspace_recovery_state_if_available(mission_id, task_id)
        return self.get_task_workspace(
            mission_id,
            task_id,
            include_finalized=True,
        )

    def record_task_intervention(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        guidance: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, object]:
        mission = self._get_mission_state(mission_id)
        record = self.get_mission(mission_id)
        task_tree = self.get_task_tree(mission_id)
        contracts = self.get_task_contracts(mission_id)

        node_map = {node.task_id: node for node in task_tree.nodes}
        contract_ids = {contract.task_id for contract in contracts}
        if task_id not in node_map and task_id not in contract_ids:
            raise MissionControlError(
                f"task {task_id!r} is not part of mission {mission_id!r}"
            )

        normalized_action = action.strip().lower()
        if normalized_action not in {"skip", "abort_branch"}:
            raise MissionControlError(
                f"unsupported task intervention action {action!r}; "
                "expected skip or abort_branch"
            )

        branch_task_id = self._resolve_intervention_branch_task_id(
            requested_task_id=task_id,
            node_map=node_map,
        )
        waived_task_ids: tuple[str, ...]
        blocked_task_ids: tuple[str, ...]
        if normalized_action == "skip":
            waived_task_ids = (task_id,)
            blocked_task_ids = ()
        else:
            waived_task_ids = self._collect_intervention_waived_tasks(
                requested_task_id=task_id,
                branch_task_id=branch_task_id,
                node_map=node_map,
                contract_ids=contract_ids,
            )
            blocked_task_ids = self._collect_intervention_blocked_tasks(
                contracts=contracts,
                node_map=node_map,
                waived_task_ids=waived_task_ids,
                branch_task_id=branch_task_id,
            )

        intervention = TaskInterventionRecord(
            action=normalized_action,
            task_id=task_id,
            branch_task_id=branch_task_id,
            waived_task_ids=waived_task_ids,
            blocked_task_ids=blocked_task_ids,
            guidance=guidance,
            decided_by=decided_by,
        )
        updated_interventions = (*record.task_interventions, intervention)

        active_mission = mission
        ready_for_gate_b = self._ready_for_gate_b_with_interventions(
            mission_id=mission_id,
            task_tree=task_tree,
            contracts=contracts,
            interventions=updated_interventions,
        )
        gate_b_opened = False
        if (
            ready_for_gate_b
            and active_mission.phase.value == "executing"
            and active_mission.current_gate is None
        ):
            previous_phase = active_mission.phase.value
            active_mission = self._mission_service.mark_delivery_ready(active_mission)
            self._missions[mission_id] = active_mission
            self._record_phase_changed(active_mission, previous_phase=previous_phase)
            self._record_event(
                mission_id,
                "mission:all_passed",
                {"ready_for_gate_b": True, "source": "intervention_recompute"},
            )
            self._record_event(
                mission_id,
                "gate:pending",
                {"gate_id": GateName.GATE_B.value},
            )
            gate_b_opened = True
        else:
            self._missions[mission_id] = active_mission

        updated_acceptance = self._update_acceptance_after_intervention(
            existing=record.acceptance_summary,
            action=normalized_action,
            task_id=task_id,
            branch_task_id=branch_task_id,
            waived_task_ids=waived_task_ids,
            blocked_task_ids=blocked_task_ids,
            ready_for_gate_b=ready_for_gate_b,
            phase=active_mission.phase.value,
        )
        updated_record = record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(active_mission),
                "acceptance_summary": updated_acceptance,
                "task_interventions": updated_interventions,
            }
        )
        self._records[mission_id] = updated_record

        self._record_event(
            mission_id,
            "task:intervened",
            {
                "task_id": task_id,
                "action": normalized_action,
                "branch_task_id": branch_task_id,
                "waived_task_ids": waived_task_ids,
                "blocked_task_ids": blocked_task_ids,
                "guidance": guidance,
                "decided_by": decided_by,
                "ready_for_gate_b": ready_for_gate_b,
                "gate_b_opened": gate_b_opened,
            },
            phase=active_mission.phase.value,
            status="applied",
            task_id=task_id,
        )
        if normalized_action == "abort_branch":
            self._record_event(
                mission_id,
                "branch:aborted",
                {
                    "requested_task_id": task_id,
                    "branch_task_id": branch_task_id,
                    "waived_task_ids": waived_task_ids,
                    "blocked_task_ids": blocked_task_ids,
                    "guidance": guidance,
                    "decided_by": decided_by,
                },
                phase=active_mission.phase.value,
                status="aborted",
                task_id=branch_task_id or task_id,
            )
        self._persist_mission_state(mission_id)

        return {
            "task_id": task_id,
            "action": normalized_action,
            "branch_task_id": branch_task_id,
            "waived_task_ids": waived_task_ids,
            "blocked_task_ids": blocked_task_ids,
            "ready_for_gate_b": ready_for_gate_b,
            "gate_b_opened": gate_b_opened,
            "intervention_count": len(updated_interventions),
            "current_phase": active_mission.phase.value,
            "current_gate": (
                active_mission.current_gate.value
                if active_mission.current_gate is not None
                else None
            ),
        }

    def _resolve_intervention_branch_task_id(
        self,
        *,
        requested_task_id: str,
        node_map: dict[str, TaskNode],
    ) -> str | None:
        requested_node = node_map.get(requested_task_id)
        if requested_node is not None and requested_node.node_type == TaskNodeType.BRANCH:
            return requested_task_id
        parent_map = self._build_task_parent_map(node_map=node_map)
        current_task_id = requested_task_id
        while current_task_id in parent_map:
            parent_task_id = parent_map[current_task_id]
            parent_node = node_map.get(parent_task_id)
            if parent_node is not None and parent_node.node_type == TaskNodeType.BRANCH:
                return parent_task_id
            current_task_id = parent_task_id
        return None

    def _build_task_parent_map(
        self,
        *,
        node_map: dict[str, TaskNode],
    ) -> dict[str, str]:
        parent_map: dict[str, str] = {}
        for node in node_map.values():
            if node.node_type != TaskNodeType.BRANCH:
                continue
            for child_task_id in node.children:
                parent_map.setdefault(child_task_id, node.task_id)
        return parent_map

    def _collect_intervention_waived_tasks(
        self,
        *,
        requested_task_id: str,
        branch_task_id: str | None,
        node_map: dict[str, TaskNode],
        contract_ids: set[str],
    ) -> tuple[str, ...]:
        if branch_task_id is None:
            return (requested_task_id,)
        pending = [branch_task_id]
        leaf_task_ids: list[str] = []
        while pending:
            current_task_id = pending.pop()
            current_node = node_map.get(current_task_id)
            if current_node is None:
                continue
            if current_node.node_type == TaskNodeType.BRANCH:
                pending.extend(reversed(current_node.children))
                continue
            if current_task_id in contract_ids:
                leaf_task_ids.append(current_task_id)
        if not leaf_task_ids and requested_task_id in contract_ids:
            return (requested_task_id,)
        return tuple(dict.fromkeys(leaf_task_ids))

    def _collect_intervention_blocked_tasks(
        self,
        *,
        contracts: tuple[TaskContract, ...],
        node_map: dict[str, TaskNode],
        waived_task_ids: tuple[str, ...],
        branch_task_id: str | None,
    ) -> tuple[str, ...]:
        waived = set(waived_task_ids)
        blocked: set[str] = set()
        branch_markers = {branch_task_id} if branch_task_id is not None else set()
        dependencies = {
            contract.task_id: self._expand_branch_dependencies_for_intervention(
                contract.depends_on,
                node_map=node_map,
            )
            for contract in contracts
        }
        changed = True
        while changed:
            changed = False
            for contract in contracts:
                task_id = contract.task_id
                if task_id in waived or task_id in blocked:
                    continue
                normalized_deps = set(dependencies.get(task_id, ()))
                raw_deps = set(contract.depends_on)
                if (
                    normalized_deps & (waived | blocked)
                    or raw_deps & branch_markers
                ):
                    blocked.add(task_id)
                    changed = True
        return tuple(sorted(blocked))

    def _expand_branch_dependencies_for_intervention(
        self,
        dependency_ids: tuple[str, ...],
        *,
        node_map: dict[str, TaskNode],
    ) -> tuple[str, ...]:
        expanded: list[str] = []
        for dependency_id in dependency_ids:
            dependency_node = node_map.get(dependency_id)
            if dependency_node is None or dependency_node.node_type != TaskNodeType.BRANCH:
                expanded.append(dependency_id)
                continue
            expanded.extend(
                self._branch_leaf_task_ids_for_intervention(
                    dependency_id,
                    node_map=node_map,
                )
            )
        return tuple(dict.fromkeys(expanded))

    def _branch_leaf_task_ids_for_intervention(
        self,
        branch_task_id: str,
        *,
        node_map: dict[str, TaskNode],
    ) -> tuple[str, ...]:
        node = node_map.get(branch_task_id)
        if node is None:
            return ()
        if node.node_type != TaskNodeType.BRANCH:
            return (branch_task_id,)
        leaf_task_ids: list[str] = []
        for child_task_id in node.children:
            child_node = node_map.get(child_task_id)
            if child_node is not None and child_node.node_type == TaskNodeType.BRANCH:
                leaf_task_ids.extend(
                    self._branch_leaf_task_ids_for_intervention(
                        child_task_id,
                        node_map=node_map,
                    )
                )
                continue
            leaf_task_ids.append(child_task_id)
        return tuple(dict.fromkeys(leaf_task_ids))

    def _ready_for_gate_b_with_interventions(
        self,
        *,
        mission_id: str,
        task_tree: TaskTree,
        contracts: tuple[TaskContract, ...],
        interventions: tuple[TaskInterventionRecord, ...],
    ) -> bool:
        try:
            qa_reports = self.get_qa_reports(mission_id)
            branch_reports = self.get_branch_acceptance_reports(mission_id)
            repository_report = self.get_repository_qa_report(mission_id)
        except MissionArtifactError:
            return False

        if repository_report.status != QAStatus.PASS:
            return False

        waived_task_ids = {
            task_id
            for intervention in interventions
            for task_id in intervention.waived_task_ids
        }
        blocked_task_ids = {
            task_id
            for intervention in interventions
            for task_id in intervention.blocked_task_ids
        }
        aborted_branch_ids = {
            intervention.branch_task_id
            for intervention in interventions
            if intervention.action == "abort_branch" and intervention.branch_task_id is not None
        }
        qa_by_task_id = {report.task_id: report for report in qa_reports}
        for contract in contracts:
            if contract.task_id in waived_task_ids or contract.task_id in blocked_task_ids:
                continue
            qa_report = qa_by_task_id.get(contract.task_id)
            if qa_report is None or qa_report.status != QAStatus.PASS:
                return False

        branch_by_task_id = {report.branch_task_id: report for report in branch_reports}
        for node in task_tree.nodes:
            if node.node_type != TaskNodeType.BRANCH or node.branch_acceptance is None:
                continue
            if node.task_id in aborted_branch_ids:
                continue
            branch_report = branch_by_task_id.get(node.task_id)
            if branch_report is None or branch_report.status != QAStatus.PASS:
                return False
        return True

    def _update_acceptance_after_intervention(
        self,
        *,
        existing: AcceptanceSummary,
        action: str,
        task_id: str,
        branch_task_id: str | None,
        waived_task_ids: tuple[str, ...],
        blocked_task_ids: tuple[str, ...],
        ready_for_gate_b: bool,
        phase: str,
    ) -> AcceptanceSummary:
        notes = tuple(
            note
            for note in existing.notes
            if not note.startswith("intervention summary:")
        )
        summary_parts = [
            f"action={action}",
            f"task={task_id}",
            f"waived={len(waived_task_ids)}",
            f"blocked={len(blocked_task_ids)}",
            f"ready_for_gate_b={ready_for_gate_b}",
        ]
        if branch_task_id is not None:
            summary_parts.insert(2, f"branch={branch_task_id}")
        updated_notes = (
            *notes,
            "intervention summary: " + ", ".join(summary_parts),
        )
        accepted = existing.accepted
        if phase == "executing":
            accepted = ready_for_gate_b
        elif ready_for_gate_b:
            accepted = True
        return existing.model_copy(
            update={
                "accepted": accepted,
                "notes": updated_notes,
            }
        )

    def decide_proposal(
        self,
        mission_id: str,
        proposal_id: str,
        *,
        action: GateAction,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> MissionRecord:
        if action not in {GateAction.APPROVE, GateAction.REJECT}:
            raise MissionControlError("proposal decisions only support approve or reject")

        mission = self._get_mission_state(mission_id)
        if mission.current_gate != GateName.GATE_C:
            raise MissionControlError("mission is not waiting on Gate C")

        record = self.get_mission(mission_id)
        proposals = record.governance_summary.proposals
        if not proposals:
            raise MissionControlError("mission has no pending proposals")

        matched = False
        updated_proposals: list[GovernanceProposal] = []
        for proposal in proposals:
            if proposal.proposal_id == proposal_id:
                matched = True
                updated_proposals.append(
                    self._governance_service.decide_proposal(
                        proposal,
                        action=action,
                        comments=comments,
                        decided_by=decided_by,
                    )
                )
                continue
            updated_proposals.append(proposal)

        if not matched:
            raise MissionControlError(f"proposal {proposal_id!r} not found")

        gate_decision = GateDecision(
            gate=GateName.GATE_C,
            action=action,
            comments=comments,
            decided_by=decided_by,
        )
        mission = self._mission_service.apply_gate_decision(mission, gate_decision)
        self._record_event(
            mission_id,
            "gate:decided",
            {
                "gate_id": GateName.GATE_C.value,
                "action": action.value,
                "proposal_id": proposal_id,
                "comments": comments,
                "decided_by": decided_by,
            },
        )
        self._record_event(
            mission_id,
            "governance:proposal_decided",
            {
                "proposal_id": proposal_id,
                "action": action.value,
            },
        )

        pending_proposals = tuple(
            proposal for proposal in updated_proposals if proposal.status == "pending"
        )
        if pending_proposals:
            mission = self._mission_service.open_gate(mission, GateName.GATE_C)
        else:
            previous_phase = mission.phase.value
            mission = self._mission_service.close_governance(mission)
            self._record_phase_changed(mission, previous_phase=previous_phase)

        self._missions[mission_id] = mission
        updated_governance = record.governance_summary.model_copy(
            update={"proposals": tuple(updated_proposals)}
        )
        updated = record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "governance_summary": updated_governance,
            }
        )
        self._records[mission_id] = updated
        self._persist_mission_state(mission_id)
        return updated.model_copy(deep=True)

    def _advance_after_gate_a(
        self,
        mission: Mission,
        *,
        executor: CodexExecutor | None,
        module: str | None,
        modules: tuple[str, ...] | None,
    ) -> MissionRecord:
        previous_phase = mission.phase.value
        brief = self.get_brief(mission.mission_id)
        memo = self.get_option_memo(mission.mission_id)
        existing_record = self.get_mission(mission.mission_id)
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
        planned_modules = (
            requested_modules
            or existing_record.planning_modules
            or memo.modules
        )
        if not planned_modules:
            raise MissionControlError("mission option memo does not define any modules")

        planned = self._workflow_service.plan_foundation(
            mission,
            modules=planned_modules,
            goal=memo.rationale,
            acceptance_criteria=brief.acceptance_criteria,
            plan_template=existing_record.planning_template,
        )
        workflow_summary = self._workflow_service.execute_foundation(
            planned.mission,
            contracts=planned.contracts,
            executor=executor or self._default_executor or StubExecutor(),
        )
        mission = workflow_summary.mission
        self._missions[mission.mission_id] = mission
        self._record_phase_changed(mission, previous_phase=previous_phase)
        execution_reports = tuple(
            ExecutionReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in workflow_summary.execution_report_ids
        )
        qa_reports = tuple(
            QAReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in workflow_summary.qa_report_ids
        )
        branch_reports = tuple(
            BranchAcceptanceReport.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in workflow_summary.branch_acceptance_report_ids
        )
        repository_report = (
            RepositoryQAReport.model_validate(
                self._get_artifact_content(workflow_summary.repository_qa_report_id)
            )
            if workflow_summary.repository_qa_report_id is not None
            else None
        )
        for report, report_artifact_id in zip(
            execution_reports,
            workflow_summary.execution_report_ids,
            strict=False,
        ):
            self._record_event(
                mission.mission_id,
                "task:execution_completed",
                {
                    "task_id": report.task_id,
                    "status": report.status.value,
                    "retry_directive": (
                        report.retry_directive.value
                        if report.retry_directive is not None
                        else None
                    ),
                    "blocked_reason": report.blocked_reason,
                    "patch_path": report.patch_path,
                    "patch_empty": report.patch_empty,
                    "changed_file_count": len(report.changed_files),
                    "unresolved_risk_count": len(report.unresolved_risks),
                    "executor_failure_kind": (
                        report.executor_failure_kind.value
                        if report.executor_failure_kind is not None
                        else None
                    ),
                    "artifact_id": report_artifact_id,
                },
                phase=mission.phase.value,
                status=report.status.value,
                task_id=report.task_id,
                artifact_id=report_artifact_id,
            )
            self._record_workspace_lifecycle_event(
                mission.mission_id,
                report.task_id,
                phase=mission.phase.value,
            )
        for qa_report, qa_artifact_id in zip(
            qa_reports,
            workflow_summary.qa_report_ids,
            strict=False,
        ):
            self._record_event(
                mission.mission_id,
                "task:qa_verdict",
                {
                    "task_id": qa_report.task_id,
                    "verdict": qa_report.status.value,
                    "failed_checks": tuple(
                        check.name
                        for check in qa_report.checks
                        if check.status.value != "pass"
                    ),
                    "blocked_reason": qa_report.blocked_reason,
                    "artifact_id": qa_artifact_id,
                },
                phase=mission.phase.value,
                status=qa_report.status.value,
                task_id=qa_report.task_id,
                artifact_id=qa_artifact_id,
            )
        for branch_report, branch_artifact_id in zip(
            branch_reports,
            workflow_summary.branch_acceptance_report_ids,
            strict=False,
        ):
            self._record_event(
                mission.mission_id,
                (
                    "branch:composed_pass"
                    if branch_report.status.value == "pass"
                    else "branch:composed_fail"
                ),
                {
                    "branch_id": branch_report.branch_task_id,
                    "status": branch_report.status.value,
                    "artifact_id": branch_artifact_id,
                },
                phase=mission.phase.value,
                status=branch_report.status.value,
                task_id=branch_report.branch_task_id,
                artifact_id=branch_artifact_id,
            )
        if workflow_summary.repository_qa_status is not None and repository_report is not None:
            self._record_event(
                mission.mission_id,
                "repository:qa_verdict",
                {
                    "status": workflow_summary.repository_qa_status.value,
                    "artifact_id": workflow_summary.repository_qa_report_id,
                    "failed_checks": tuple(
                        check.name
                        for check in repository_report.checks
                        if check.status.value != "pass"
                    ),
                },
                phase=mission.phase.value,
                status=workflow_summary.repository_qa_status.value,
                artifact_id=workflow_summary.repository_qa_report_id,
            )
        if workflow_summary.ready_for_gate_b:
            self._record_event(
                mission.mission_id,
                "mission:all_passed",
                {"ready_for_gate_b": True},
            )
            self._record_event(
                mission.mission_id,
                "gate:pending",
                {"gate_id": GateName.GATE_B.value},
            )

        acceptance_summary = AcceptanceSummary(
            accepted=workflow_summary.ready_for_gate_b,
            criteria=(
                *workflow_summary.qa_report_ids,
                *workflow_summary.branch_acceptance_report_ids,
                *(
                    (workflow_summary.repository_qa_report_id,)
                    if workflow_summary.repository_qa_report_id is not None
                    else ()
                ),
            ),
            notes=(
                "foundation workflow executed after Gate A approval",
                (
                    "repository qa status: "
                    f"{workflow_summary.repository_qa_status.value}"
                    if workflow_summary.repository_qa_status is not None
                    else "repository qa status: skipped"
                ),
            ),
        )
        record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "planning_modules": planned_modules,
                "acceptance_summary": acceptance_summary,
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "task_tree_id": workflow_summary.task_tree_artifact_id,
                        "task_contract_ids": workflow_summary.task_contract_ids,
                        "execution_report_ids": workflow_summary.execution_report_ids,
                        "qa_report_ids": workflow_summary.qa_report_ids,
                        "branch_acceptance_report_ids": (
                            workflow_summary.branch_acceptance_report_ids
                        ),
                        "repository_qa_report_id": workflow_summary.repository_qa_report_id,
                    }
                ),
            }
        )
        self._records[mission.mission_id] = record
        self._persist_mission_state(mission.mission_id)
        return record.model_copy(deep=True)

    def _rebuild_after_gate_a_revision(
        self,
        mission: Mission,
        *,
        decision: GateDecision,
        module: str | None,
        modules: tuple[str, ...] | None,
    ) -> MissionRecord:
        existing_record = self.get_mission(mission.mission_id)
        current_brief = self.get_brief(mission.mission_id)
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
        revision_comments = self._collect_gate_revision_comments(mission, GateName.GATE_A)
        revision_iteration = len(revision_comments)
        regenerated_bundle = self._decision_service.build_bundle(
            mission.raw_request,
            coding_profile=current_brief.coding_profile,
            revision_comments=revision_comments,
        )

        brief_artifact_id = self._decision_revision_artifact_id(
            "mission_brief",
            mission.mission_id,
            revision_iteration,
        )
        cards_artifact_id = self._decision_revision_artifact_id(
            "viewpoint_cards",
            mission.mission_id,
            revision_iteration,
        )
        memo_artifact_id = self._decision_revision_artifact_id(
            "option_memo",
            mission.mission_id,
            revision_iteration,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=brief_artifact_id,
            model=regenerated_bundle.mission_brief,
            produced_by="strategist",
        )
        mission = self._store_viewpoint_cards_with_id(
            mission,
            artifact_id=cards_artifact_id,
            bundle=regenerated_bundle,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=memo_artifact_id,
            model=regenerated_bundle.option_memo,
            produced_by="decider",
        )
        previous_phase = mission.phase.value
        mission = self._mission_service.open_gate(mission, GateName.GATE_A)
        self._missions[mission.mission_id] = mission
        self._record_phase_changed(mission, previous_phase=previous_phase)
        self._record_event(
            mission.mission_id,
            "decision:reconverged",
            {
                "reason": "gate_a_revise",
                "revision_iteration": revision_iteration,
                "latest_revision": revision_comments[-1] if revision_comments else None,
                "revision_comments": revision_comments,
                "modules": regenerated_bundle.option_memo.modules,
            },
        )
        self._record_event(
            mission.mission_id,
            "gate:pending",
            {"gate_id": GateName.GATE_A.value},
        )

        updated_record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "planning_modules": requested_modules or existing_record.planning_modules,
                "acceptance_summary": AcceptanceSummary(
                    accepted=False,
                    notes=("awaiting Gate A approval after human revision",),
                ),
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "mission_brief_id": brief_artifact_id,
                        "viewpoint_cards_id": cards_artifact_id,
                        "option_memo_id": memo_artifact_id,
                    }
                ),
            }
        )
        self._records[mission.mission_id] = updated_record
        self._persist_mission_state(mission.mission_id)
        return updated_record.model_copy(deep=True)

    def _resolve_requested_modules(
        self,
        *,
        module: str | None,
        modules: tuple[str, ...] | None,
    ) -> tuple[str, ...]:
        if module is not None and modules is not None:
            raise MissionControlError("provide either module or modules, not both")

        if module is not None:
            normalized = module.strip()
            if not normalized:
                raise MissionControlError("module must not be empty")
            return (normalized,)

        if modules is None:
            return ()

        normalized_modules = tuple(
            dict.fromkeys(item.strip() for item in modules if item.strip())
        )
        if not normalized_modules:
            raise MissionControlError("modules must contain at least one non-empty module name")
        return normalized_modules

    def _resolve_requested_plan_template(
        self,
        plan_template: PlanTemplate | str | None,
    ) -> PlanTemplate | None:
        if plan_template is None:
            return None
        if isinstance(plan_template, PlanTemplate):
            return plan_template
        normalized = plan_template.strip().lower()
        try:
            return PlanTemplate(normalized)
        except ValueError as exc:
            supported = ", ".join(template.value for template in PlanTemplate)
            raise MissionControlError(
                f"unsupported plan_template {plan_template!r}; expected one of: {supported}"
            ) from exc

    def _get_task_contract(self, mission_id: str, task_id: str) -> TaskContract:
        for contract in self.get_task_contracts(mission_id):
            if contract.task_id == task_id:
                return contract
        raise MissionArtifactError(
            f"task contract for task {task_id!r} in mission {mission_id!r} is not available"
        )

    def _record_workspace_recovery_state_if_available(
        self,
        mission_id: str,
        task_id: str,
    ) -> None:
        if self._workspace_root is None:
            return
        metadata = read_task_workspace_record(self._workspace_root / mission_id / task_id)
        if not metadata:
            return
        self._record_workspace_lifecycle_event(mission_id, task_id)
        self._persist_mission_state(mission_id)

    def _advance_after_gate_b(self, mission: Mission) -> MissionRecord:
        previous_phase = mission.phase.value
        current_record = self.get_mission(mission.mission_id)
        execution_reports = self.get_execution_reports(mission.mission_id)
        qa_artifact_ids_by_task_id = {
            report.task_id: artifact_id
            for report, artifact_id in zip(
                self.get_qa_reports(mission.mission_id),
                current_record.artifact_refs.qa_report_ids,
                strict=False,
            )
        }
        decision_entry = self._governance_service.record_decision(
            mission_id=mission.mission_id,
            summary="mission completed through gate approval flow",
            artifact_refs=mission.artifact_ids,
        )
        failures = tuple(
            self._governance_service.record_failure(
                source=f"execution:{report.task_id}",
                summary=report.summary,
                retry_directive=(
                    report.retry_directive.value
                    if report.retry_directive is not None
                    else None
                ),
                unresolved_risks=report.unresolved_risks,
                artifact_refs=tuple(
                    ref
                    for ref in (
                        execution_artifact_id,
                        qa_artifact_ids_by_task_id.get(report.task_id),
                    )
                    if ref is not None
                ),
            )
            for report, execution_artifact_id in zip(
                execution_reports,
                current_record.artifact_refs.execution_report_ids,
                strict=False,
            )
            if report.unresolved_risks
        )
        governance_summary = self._governance_service.summarize(
            decisions=(decision_entry,),
            failures=failures,
        )
        if governance_summary.proposals:
            mission = self._mission_service.open_gate(mission, GateName.GATE_C)
            for proposal in governance_summary.proposals:
                self._record_event(
                    mission.mission_id,
                    "governance:proposal_created",
                    {
                        "proposal_id": proposal.proposal_id,
                        "type": proposal.proposal_type.value,
                    },
                )
            self._record_event(
                mission.mission_id,
                "gate:pending",
                {"gate_id": GateName.GATE_C.value},
            )
        else:
            mission = self._mission_service.close_governance(mission)
            self._record_phase_changed(mission, previous_phase=previous_phase)
        self._missions[mission.mission_id] = mission

        record = self.get_mission(mission.mission_id).model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "governance_summary": governance_summary,
            }
        )
        self._records[mission.mission_id] = record
        self._persist_mission_state(mission.mission_id)
        return record.model_copy(deep=True)

    def _get_mission_state(self, mission_id: str) -> Mission:
        mission = self._missions.get(mission_id)
        if mission is None:
            raise MissionNotFoundError(f"mission {mission_id!r} not found")
        return mission

    def _store_artifact(
        self,
        mission: Mission,
        prefix: str,
        model: StrictModel,
        *,
        produced_by: str,
    ) -> Mission:
        artifact_id = f"{prefix}:{mission.mission_id}"
        return self._store_artifact_with_id(
            mission,
            artifact_id=artifact_id,
            model=model,
            produced_by=produced_by,
        )

    def _store_artifact_with_id(
        self,
        mission: Mission,
        *,
        artifact_id: str,
        model: StrictModel,
        produced_by: str,
    ) -> Mission:
        self._artifact_store.put(
            ArtifactEnvelope.from_model(
                artifact_id,
                model,
                produced_by=produced_by,
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _store_viewpoint_cards(self, mission: Mission, bundle: DecisionBundle) -> Mission:
        artifact_id = f"viewpoint_cards:{mission.mission_id}"
        return self._store_viewpoint_cards_with_id(
            mission,
            artifact_id=artifact_id,
            bundle=bundle,
        )

    def _store_viewpoint_cards_with_id(
        self,
        mission: Mission,
        *,
        artifact_id: str,
        bundle: DecisionBundle,
    ) -> Mission:
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type="generic",
                produced_by="decision",
                content={"cards": [card.model_dump(mode="python") for card in bundle.cards]},
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _decision_revision_artifact_id(
        self,
        prefix: str,
        mission_id: str,
        revision_iteration: int,
    ) -> str:
        return f"{prefix}:{mission_id}:rev:{revision_iteration}"

    def _get_artifact_content(self, artifact_id: str | None) -> dict[str, object]:
        if not artifact_id:
            raise MissionArtifactError("artifact id must not be empty")
        try:
            stored = self._artifact_store.get(artifact_id)
        except ArtifactNotFoundError as exc:
            raise MissionArtifactError(
                f"artifact {artifact_id!r} is missing from the store"
            ) from exc
        return stored.artifact.content

    def _build_workspace_payload(self, workspace_path: Path) -> dict[str, object]:
        raw_metadata = read_task_workspace_record(workspace_path)
        task_id = raw_metadata.get("task_id") if raw_metadata else None
        lifecycle_status = self._coerce_optional_str(raw_metadata.get("lifecycle_status"))
        payload: dict[str, object] = {
            "task_id": task_id if isinstance(task_id, str) and task_id else workspace_path.name,
            "workspace_path": str(workspace_path.resolve()),
        }
        if not raw_metadata:
            return payload
        payload["metadata"] = raw_metadata
        if lifecycle_status is not None:
            payload["lifecycle_status"] = lifecycle_status
        payload["workspace_openable"] = bool(
            raw_metadata.get("openable", self._workspace_entry_is_openable(raw_metadata))
        )
        recovery_action = self._coerce_optional_str(raw_metadata.get("recovery_action"))
        if recovery_action is not None:
            payload["recovery_action"] = recovery_action
        recovery_state = self._coerce_optional_str(raw_metadata.get("recovery_state"))
        if recovery_state is not None:
            payload["recovery_state"] = recovery_state
        if isinstance(raw_metadata.get("retry_safe"), bool):
            payload["retry_safe"] = raw_metadata["retry_safe"]
        if isinstance(raw_metadata.get("cleanup_safe"), bool):
            payload["cleanup_safe"] = raw_metadata["cleanup_safe"]
        if isinstance(raw_metadata.get("manual_resolution_required"), bool):
            payload["manual_resolution_required"] = raw_metadata["manual_resolution_required"]
        if isinstance(raw_metadata.get("terminal"), bool):
            payload["terminal"] = raw_metadata["terminal"]
        last_transition_at = self._coerce_optional_str(raw_metadata.get("last_transition_at"))
        if last_transition_at is not None:
            payload["last_transition_at"] = last_transition_at
        payload["recommended_action"] = self._workspace_recommended_action(raw_metadata)
        payload["recovery_hint"] = self._workspace_recovery_hint(raw_metadata)
        return payload

    @staticmethod
    def _workspace_entry_is_openable(metadata: dict[str, object]) -> bool:
        return metadata.get("workspace_exists") is not False

    def _workspace_recommended_action(self, metadata: dict[str, object]) -> str:
        recovery_action = self._coerce_optional_str(metadata.get("recovery_action"))
        if recovery_action == WorkspaceRecoveryAction.OPEN.value:
            return "open_workspace"
        if recovery_action == WorkspaceRecoveryAction.RETRY.value:
            return "retry_from_workspace"
        if recovery_action == WorkspaceRecoveryAction.MANUAL_RESOLUTION.value:
            return "inspect_and_resolve"
        if recovery_action == WorkspaceRecoveryAction.CLEANUP.value:
            return "review_merge_result"

        lifecycle_status = self._coerce_optional_str(metadata.get("lifecycle_status"))
        if lifecycle_status in {
            WorkspaceLifecycleStatus.ACTIVE.value,
            WorkspaceLifecycleStatus.RETAINED.value,
        } and self._workspace_entry_is_openable(metadata):
            return "open_workspace"
        if lifecycle_status == WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
            return "inspect_and_resolve"
        if lifecycle_status == WorkspaceLifecycleStatus.MERGED.value:
            return "review_merge_result"
        if lifecycle_status == WorkspaceLifecycleStatus.CLEANED.value:
            return "retry_to_recreate"
        return "inspect_workspaces"

    def _workspace_recovery_hint(self, metadata: dict[str, object]) -> str:
        lifecycle_status = self._coerce_optional_str(metadata.get("lifecycle_status"))
        merge_block_detail = self._coerce_optional_str(metadata.get("merge_block_detail"))
        merge_block_reason = self._coerce_optional_str(metadata.get("merge_block_reason"))
        finalized_reason = self._coerce_optional_str(metadata.get("finalized_reason"))
        if lifecycle_status == WorkspaceLifecycleStatus.ACTIVE.value:
            return "workspace is active and can be opened directly"
        if lifecycle_status == WorkspaceLifecycleStatus.RETAINED.value:
            return (
                "workspace was retained after execution failure or block; "
                "inspect and retry from this preserved context"
            )
        if lifecycle_status == WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
            if merge_block_reason == WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH.value:
                return (
                    "workspace merge is retryable after checking out target_branch "
                    "at project_root"
                )
            if merge_block_reason == WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED.value:
                return (
                    "workspace merge is retryable after refreshing the workspace "
                    "against latest project_root owned_paths"
                )
            return merge_block_detail or (
                "workspace merge was blocked; inspect conflict details before "
                "retrying or cleaning up"
            )
        if lifecycle_status == WorkspaceLifecycleStatus.MERGED.value:
            return (
                "workspace changes were merged back to project_root; "
                "cleanup is safe when inspection is complete"
            )
        if lifecycle_status == WorkspaceLifecycleStatus.CLEANED.value:
            if finalized_reason:
                return (
                    "workspace has already been cleaned; "
                    "recreate it via retry if more execution context is needed "
                    f"({finalized_reason})"
                )
            return (
                "workspace has already been cleaned; recreate it via retry "
                "if more execution context is needed"
            )
        return (
            "workspace lifecycle is unknown; inspect metadata before taking action"
        )

    def _record_workspace_lifecycle_event(
        self,
        mission_id: str,
        task_id: str,
        *,
        phase: str | None = None,
    ) -> None:
        if self._workspace_root is None:
            return
        metadata = read_task_workspace_record(self._workspace_root / mission_id / task_id)
        if not metadata:
            return
        lifecycle_status = metadata.get("lifecycle_status")
        self._record_event(
            mission_id,
            "workspace:lifecycle",
            {
                "task_id": task_id,
                "lifecycle_status": metadata.get("lifecycle_status"),
                "workspace_exists": metadata.get("workspace_exists"),
                "mergeable": metadata.get("mergeable"),
                "finalized_reason": metadata.get("finalized_reason"),
                "merge_block_reason": metadata.get("merge_block_reason"),
                "merge_block_detail": metadata.get("merge_block_detail"),
                "workspace_mode": metadata.get("workspace_mode"),
            },
            phase=phase,
            status=lifecycle_status if isinstance(lifecycle_status, str) else None,
            task_id=task_id,
        )

    def _build_gate_review_package(
        self,
        mission_id: str,
        gate: GateName,
    ) -> GateAReviewPackage | GateBReviewPackage | GateCReviewPackage:
        if gate == GateName.GATE_A:
            return GateAReviewPackage(
                brief=self.get_brief(mission_id),
                option_memo=self.get_option_memo(mission_id),
                cards=self.get_cards(mission_id),
            )
        if gate == GateName.GATE_B:
            brief = self.get_brief(mission_id)
            option_memo = self.get_option_memo(mission_id)
            try:
                task_tree = self.get_task_tree(mission_id)
                task_contracts = self.get_task_contracts(mission_id)
                execution_reports = self.get_execution_reports(mission_id)
                qa_reports = self.get_qa_reports(mission_id)
                branch_reports = self.get_branch_acceptance_reports(mission_id)
                repository_report = self.get_repository_qa_report(mission_id)
                task_interventions = self.get_task_interventions(mission_id)
            except MissionArtifactError:
                task_tree = None
                task_contracts = ()
                execution_reports = ()
                qa_reports = ()
                branch_reports = ()
                repository_report = None
                task_interventions = ()
            acceptance = self.get_acceptance(mission_id)
            return GateBReviewPackage(
                brief=brief,
                option_memo=option_memo,
                task_tree=task_tree,
                execution_reports=execution_reports,
                qa_reports=qa_reports,
                branch_acceptance_reports=branch_reports,
                repository_qa_report=repository_report,
                acceptance=acceptance,
                gate_b_checklist=self._build_gate_b_checklist(
                    brief=brief,
                    option_memo=option_memo,
                    task_tree=task_tree,
                    task_contracts=task_contracts,
                    execution_reports=execution_reports,
                    qa_reports=qa_reports,
                    branch_reports=branch_reports,
                    repository_report=repository_report,
                    task_interventions=task_interventions,
                    acceptance=acceptance,
                ),
            )
        governance = self.get_governance(mission_id)
        return GateCReviewPackage(
            governance=governance,
            decision_log=governance.decisions,
            failure_registry=governance.failures,
            proposals=governance.proposals,
        )

    def _build_gate_b_checklist(
        self,
        *,
        brief: MissionBrief,
        option_memo: OptionMemo,
        task_tree: TaskTree | None,
        task_contracts: tuple[TaskContract, ...],
        execution_reports: tuple[ExecutionReport, ...],
        qa_reports: tuple[QAReport, ...],
        branch_reports: tuple[BranchAcceptanceReport, ...],
        repository_report: RepositoryQAReport | None,
        task_interventions: tuple[TaskInterventionRecord, ...],
        acceptance: AcceptanceSummary,
    ) -> GateBChecklist:
        return GateBChecklist(
            requirement_coverage=self._build_requirement_coverage_items(
                brief=brief,
                option_memo=option_memo,
                task_tree=task_tree,
                task_contracts=task_contracts,
                execution_reports=execution_reports,
                qa_reports=qa_reports,
                acceptance=acceptance,
            ),
            risk_assessment=self._build_risk_assessment_items(
                execution_reports=execution_reports,
                repository_report=repository_report,
                task_interventions=task_interventions,
            ),
            documentation_check=self._build_documentation_check_items(
                task_contracts=task_contracts,
                execution_reports=execution_reports,
                branch_reports=branch_reports,
            ),
        )

    def _build_requirement_coverage_items(
        self,
        *,
        brief: MissionBrief,
        option_memo: OptionMemo,
        task_tree: TaskTree | None,
        task_contracts: tuple[TaskContract, ...],
        execution_reports: tuple[ExecutionReport, ...],
        qa_reports: tuple[QAReport, ...],
        acceptance: AcceptanceSummary,
    ) -> tuple[RequirementCoverageItem, ...]:
        if not brief.acceptance_criteria:
            fallback_status = (
                CoverageStatus.COVERED if acceptance.accepted else CoverageStatus.PARTIAL
            )
            return (
                RequirementCoverageItem(
                    criterion="mission acceptance summary",
                    evidence=("acceptance summary generated from workflow artifacts",),
                    status=fallback_status,
                ),
            )

        qa_pass_count = sum(report.status == QAStatus.PASS for report in qa_reports)
        qa_total = len(qa_reports)
        execution_succeeded_count = sum(
            report.status == ExecutionStatus.SUCCEEDED for report in execution_reports
        )

        items: list[RequirementCoverageItem] = []
        for criterion in brief.acceptance_criteria:
            lowered = criterion.lower()
            evidence: list[str] = []
            status = CoverageStatus.UNCOVERED

            if "mission brief" in lowered and brief.goal:
                status = CoverageStatus.COVERED
                evidence.append("mission brief artifact is present")

            if "viewpoint" in lowered and option_memo.recommended_option:
                status = CoverageStatus.COVERED
                evidence.append("option memo was converged from decision viewpoints")

            if "option memo" in lowered and option_memo.modules:
                status = CoverageStatus.COVERED
                evidence.append(
                    f"option memo defines modules: {', '.join(option_memo.modules)}"
                )

            if "task contract" in lowered and task_contracts:
                status = CoverageStatus.COVERED
                evidence.append(f"generated {len(task_contracts)} task contracts")

            if "task tree" in lowered and task_tree is not None:
                status = CoverageStatus.COVERED
                evidence.append(f"task tree contains {len(task_tree.nodes)} nodes")

            if "execution report" in lowered or "execution reports" in lowered:
                if execution_reports and execution_succeeded_count == len(execution_reports):
                    status = CoverageStatus.COVERED
                elif execution_reports:
                    status = CoverageStatus.PARTIAL
                evidence.append(
                    "execution reports "
                    f"{execution_succeeded_count}/{len(execution_reports)} succeeded"
                )

            if "qa evaluation" in lowered or "qa" in lowered:
                if qa_total and qa_pass_count == qa_total:
                    status = CoverageStatus.COVERED
                elif qa_total:
                    status = CoverageStatus.PARTIAL
                evidence.append(f"qa reports {qa_pass_count}/{qa_total} passed")

            if "public-facing service boundar" in lowered:
                if "api" in option_memo.modules:
                    status = CoverageStatus.COVERED
                    evidence.append("api module is present in option memo modules")
                elif option_memo.modules:
                    status = CoverageStatus.PARTIAL
                    evidence.append("modules are present but no explicit api module")

            if status == CoverageStatus.UNCOVERED:
                if acceptance.accepted:
                    status = CoverageStatus.COVERED
                    evidence.append("acceptance summary is approved")
                elif execution_reports or qa_reports:
                    status = CoverageStatus.PARTIAL
                    evidence.append("workflow artifacts exist but acceptance is pending")

            if not evidence:
                evidence.append("no direct evidence was linked for this criterion yet")

            items.append(
                RequirementCoverageItem(
                    criterion=criterion,
                    evidence=tuple(evidence),
                    status=status,
                )
            )
        return tuple(items)

    def _build_risk_assessment_items(
        self,
        *,
        execution_reports: tuple[ExecutionReport, ...],
        repository_report: RepositoryQAReport | None,
        task_interventions: tuple[TaskInterventionRecord, ...],
    ) -> tuple[RiskAssessmentItem, ...]:
        items: list[RiskAssessmentItem] = []
        seen: set[tuple[str, str]] = set()

        for report in execution_reports:
            severity = (
                RiskSeverity.HIGH
                if report.status != ExecutionStatus.SUCCEEDED
                else RiskSeverity.LOW
            )
            for risk in report.unresolved_risks:
                key = (risk, report.task_id)
                if key in seen:
                    continue
                seen.add(key)
                items.append(
                    RiskAssessmentItem(
                        risk=risk,
                        source=f"execution_report:{report.task_id}",
                        severity=severity,
                    )
                )

        if repository_report is not None:
            for check in repository_report.checks:
                if check.status.value == "pass":
                    continue
                risk_text = f"repository check failed: {check.name}"
                key = (risk_text, check.name)
                if key in seen:
                    continue
                seen.add(key)
                severity = (
                    RiskSeverity.HIGH
                    if check.status.value == "blocked"
                    else RiskSeverity.MEDIUM
                )
                items.append(
                    RiskAssessmentItem(
                        risk=risk_text,
                        source=f"repository_qa_report:{check.name}",
                        severity=severity,
                    )
                )
        for intervention in task_interventions:
            if intervention.action != "abort_branch":
                continue
            branch_label = intervention.branch_task_id or intervention.task_id
            branch_risk = f"branch {branch_label} was aborted by human intervention"
            key = (branch_risk, branch_label)
            if key not in seen:
                seen.add(key)
                items.append(
                    RiskAssessmentItem(
                        risk=branch_risk,
                        source=f"task_intervention:{intervention.task_id}",
                        severity=RiskSeverity.MEDIUM,
                    )
                )
            if intervention.blocked_task_ids:
                blocked_risk = (
                    "downstream tasks were waived after branch abort: "
                    + ", ".join(intervention.blocked_task_ids)
                )
                blocked_key = (blocked_risk, intervention.task_id)
                if blocked_key in seen:
                    continue
                seen.add(blocked_key)
                items.append(
                    RiskAssessmentItem(
                        risk=blocked_risk,
                        source=f"task_intervention:{intervention.task_id}",
                        severity=RiskSeverity.LOW,
                    )
                )
        return tuple(items)

    def _build_documentation_check_items(
        self,
        *,
        task_contracts: tuple[TaskContract, ...],
        execution_reports: tuple[ExecutionReport, ...],
        branch_reports: tuple[BranchAcceptanceReport, ...],
    ) -> tuple[DocumentationChecklistItem, ...]:
        updated_docs = {
            doc_path.strip()
            for report in execution_reports
            for doc_path in report.docs_updated
            if doc_path.strip()
        }
        required_docs = {
            doc_path.strip()
            for contract in task_contracts
            for doc_path in contract.docs
            if doc_path.strip()
        }
        required_docs.update({"SDK使用说明.md", "开发者API说明文档.md"})
        if branch_reports:
            required_docs.add("README.md")

        items: list[DocumentationChecklistItem] = []
        for doc_path in sorted(required_docs):
            status = self._documentation_item_status(
                doc_path=doc_path,
                updated_docs=updated_docs,
            )
            items.append(DocumentationChecklistItem(item=doc_path, status=status))
        return tuple(items)

    def _documentation_item_status(
        self,
        *,
        doc_path: str,
        updated_docs: set[str],
    ) -> DocumentationStatus:
        if doc_path in updated_docs:
            return DocumentationStatus.PASS
        if (self._workflow_service.codebase_root / doc_path).exists():
            return DocumentationStatus.PASS
        return DocumentationStatus.FAIL

    def _build_gate_summary(
        self,
        mission: Mission,
        gate: GateName,
        status: str,
    ) -> str:
        if gate == GateName.GATE_A:
            if mission.current_gate == GateName.GATE_A:
                return "mission brief and option memo are ready for direction approval"
            return "Gate A packages the brief, viewpoint cards, and option memo for review"
        if gate == GateName.GATE_B:
            if mission.current_gate == GateName.GATE_B:
                return (
                    "execution reports, QA verdicts, and branch acceptance "
                    "are ready for delivery approval"
                )
            return "Gate B packages delivery evidence and acceptance reports for review"
        if mission.current_gate == GateName.GATE_C:
            return "governance proposals are waiting for human rule decisions"
        if status == "decided":
            return "Gate C proposals have already been resolved for this mission"
        return (
            "Gate C packages governance history and proposals "
            "when unresolved risks require review"
        )

    def _record_event(
        self,
        mission_id: str,
        event_type: str,
        payload: dict[str, object],
        *,
        phase: str | None = None,
        status: str | None = None,
        task_id: str | None = None,
        artifact_id: str | None = None,
    ) -> MissionEvent:
        enriched_payload = dict(payload)
        event_context = enriched_payload.get("_event_context")
        if not isinstance(event_context, dict):
            event_context = {}
        mission = self._missions.get(mission_id)
        if phase is not None:
            event_context["phase"] = phase
        elif mission is not None:
            event_context.setdefault("phase", mission.phase.value)
        if mission is not None and mission.current_gate is not None:
            event_context.setdefault("current_gate", mission.current_gate.value)
        if status is not None:
            event_context["status"] = status
        if task_id is not None:
            event_context["task_id"] = task_id
        if artifact_id is not None:
            event_context["artifact_id"] = artifact_id
        enriched_payload["_event_context"] = event_context
        event = self._event_store.append(
            mission_id=mission_id,
            event_type=event_type,
            payload=enriched_payload,
        )
        self._record_operation_from_event(mission_id, event_type, enriched_payload)
        return event

    def _record_phase_changed(
        self,
        mission: Mission,
        *,
        previous_phase: str | None = None,
    ) -> None:
        self._record_event(
            mission.mission_id,
            "mission:phase_changed",
            {
                "from": previous_phase,
                "to": mission.phase.value,
                "status": mission.status.value,
            },
        )

    def _collect_gate_revision_comments(
        self,
        mission: Mission,
        gate: GateName,
    ) -> tuple[str, ...]:
        return tuple(
            decision.comments
            for decision in mission.gate_history
            if decision.gate == gate
            and decision.action == GateAction.REVISE
            and decision.comments is not None
            and decision.comments.strip()
        )

    def _runtime_check_state_repository(
        self,
        mission_id: str,
        state_json_path: Path | None,
    ) -> RuntimeHealthCheck:
        if self._state_repository is None or state_json_path is None:
            return RuntimeHealthCheck(
                check_id="state_repository_configured",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "runtime started without persistent state repository; "
                    "resume/recovery across restarts is unavailable"
                ),
                recommendation=(
                    "start runtime with --state-root to persist mission state under "
                    "<project_root>/.codemesh"
                ),
            )
        if not state_json_path.exists():
            return RuntimeHealthCheck(
                check_id="state_file_present",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail=(
                    f"state snapshot is missing for mission {mission_id!r}: "
                    f"{state_json_path}"
                ),
                recommendation="re-run mission action to force persistence or recover from backup",
            )
        return RuntimeHealthCheck(
            check_id="state_file_present",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail=f"state snapshot is present at {state_json_path}",
        )

    def _runtime_check_state_snapshot(
        self,
        *,
        mission: Mission,
        state_json_path: Path | None,
    ) -> RuntimeHealthCheck:
        if state_json_path is None or not state_json_path.exists():
            return RuntimeHealthCheck(
                check_id="state_snapshot_consistency",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail="state snapshot consistency check skipped because state file is unavailable",
                recommendation="inspect state repository health first",
            )
        try:
            payload = json.loads(state_json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return RuntimeHealthCheck(
                check_id="state_snapshot_consistency",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail=f"state snapshot is invalid JSON: {exc}",
                recommendation="repair or regenerate state.json before resuming mission",
            )
        if not isinstance(payload, dict):
            return RuntimeHealthCheck(
                check_id="state_snapshot_consistency",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail="state snapshot payload is not a JSON object",
                recommendation="repair state.json structure and re-run mission persistence",
            )
        persisted_mission = payload.get("mission")
        if not isinstance(persisted_mission, dict):
            return RuntimeHealthCheck(
                check_id="state_snapshot_consistency",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail="state snapshot does not include a valid mission payload",
                recommendation="repair state.json and ensure mission payload is persisted",
            )
        drift_fields: list[str] = []
        persisted_phase = persisted_mission.get("phase")
        if persisted_phase != mission.phase.value:
            drift_fields.append("phase")
        persisted_status = persisted_mission.get("status")
        if persisted_status != mission.status.value:
            drift_fields.append("status")
        persisted_gate = persisted_mission.get("current_gate")
        current_gate = mission.current_gate.value if mission.current_gate is not None else None
        if persisted_gate != current_gate:
            drift_fields.append("current_gate")
        if persisted_mission.get("mission_id") != mission.mission_id:
            drift_fields.append("mission_id")
        if drift_fields:
            return RuntimeHealthCheck(
                check_id="state_snapshot_consistency",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "state snapshot differs from in-memory mission fields: "
                    + ", ".join(sorted(drift_fields))
                ),
                recommendation="run any mission mutation command to persist latest snapshot",
            )
        return RuntimeHealthCheck(
            check_id="state_snapshot_consistency",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail="state snapshot matches in-memory mission phase/status/gate",
        )

    def _runtime_check_artifact_integrity(
        self,
        *,
        mission: Mission,
        record: MissionRecord,
    ) -> RuntimeHealthCheck:
        reference_ids: list[str] = []
        refs_payload = record.artifact_refs.model_dump(mode="python")
        for value in refs_payload.values():
            if isinstance(value, str):
                if value:
                    reference_ids.append(value)
                continue
            if isinstance(value, tuple):
                reference_ids.extend(
                    item for item in value if isinstance(item, str) and item
                )
        missing_refs = sorted(
            artifact_id
            for artifact_id in set(reference_ids)
            if not self._artifact_store.exists(artifact_id)
        )
        if missing_refs:
            preview = ", ".join(missing_refs[:3])
            if len(missing_refs) > 3:
                preview += ", ..."
            return RuntimeHealthCheck(
                check_id="artifact_reference_integrity",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail=(
                    f"{len(missing_refs)} artifact reference(s) are missing from artifact store: "
                    f"{preview}"
                ),
                recommendation=(
                    "restore missing artifacts from persisted state or regenerate mission artifacts"
                ),
            )
        missing_from_snapshot = sorted(set(reference_ids) - set(mission.artifact_ids))
        if missing_from_snapshot:
            preview = ", ".join(missing_from_snapshot[:3])
            if len(missing_from_snapshot) > 3:
                preview += ", ..."
            return RuntimeHealthCheck(
                check_id="artifact_reference_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "artifact refs are available but mission snapshot artifact_ids misses "
                    f"{len(missing_from_snapshot)} item(s): {preview}"
                ),
                recommendation=(
                    "trigger mission persistence to refresh mission_snapshot.artifact_ids"
                ),
            )
        return RuntimeHealthCheck(
            check_id="artifact_reference_integrity",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail=(
                f"artifact references are consistent ({len(reference_ids)} refs resolved)"
            ),
        )

    def _runtime_check_patch_integrity(
        self,
        *,
        mission_id: str,
        patch_root: Path | None,
    ) -> RuntimeHealthCheck:
        reports = self.get_execution_reports(mission_id)
        patch_reports = tuple(report for report in reports if report.patch_path is not None)
        if not patch_reports:
            return RuntimeHealthCheck(
                check_id="patch_artifact_integrity",
                status=RuntimeHealthCheckStatus.PASS,
                severity=RuntimeHealthSeverity.HEALTHY,
                detail="no patch artifacts recorded for current mission scope",
            )
        missing_tasks: list[str] = []
        outside_patch_root_tasks: list[str] = []
        for report in patch_reports:
            patch_path = Path(str(report.patch_path)).expanduser().resolve()
            if not patch_path.exists():
                missing_tasks.append(report.task_id)
                continue
            if patch_root is not None and not patch_path.is_relative_to(patch_root):
                outside_patch_root_tasks.append(report.task_id)
        if missing_tasks:
            return RuntimeHealthCheck(
                check_id="patch_artifact_integrity",
                status=RuntimeHealthCheckStatus.FAIL,
                severity=RuntimeHealthSeverity.CRITICAL,
                detail=(
                    "patch artifact files are missing for tasks: "
                    + ", ".join(sorted(missing_tasks))
                ),
                recommendation="re-run affected tasks to regenerate patch artifacts",
            )
        if outside_patch_root_tasks:
            return RuntimeHealthCheck(
                check_id="patch_artifact_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "patch artifacts exist outside state patch root for tasks: "
                    + ", ".join(sorted(outside_patch_root_tasks))
                ),
                recommendation="align patch storage under state_root/patches/<mission_id>",
            )
        return RuntimeHealthCheck(
            check_id="patch_artifact_integrity",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail=f"patch artifacts are readable for {len(patch_reports)} task(s)",
        )

    def _runtime_check_workspace_lifecycle(
        self,
        *,
        mission_id: str,
        workspace_root: Path | None,
    ) -> RuntimeHealthCheck:
        if workspace_root is None:
            return RuntimeHealthCheck(
                check_id="workspace_lifecycle_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail="workspace protocol is disabled for this runtime",
                recommendation="start runtime with --state-root to enable workspace lifecycle",
            )
        entries = self.list_task_workspaces(mission_id)
        if not entries:
            return RuntimeHealthCheck(
                check_id="workspace_lifecycle_integrity",
                status=RuntimeHealthCheckStatus.PASS,
                severity=RuntimeHealthSeverity.HEALTHY,
                detail="workspace lifecycle has no tracked entries yet",
            )
        manual_resolution = [
            str(entry.get("task_id"))
            for entry in entries
            if entry.get("manual_resolution_required") is True
        ]
        if manual_resolution:
            return RuntimeHealthCheck(
                check_id="workspace_lifecycle_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "workspace lifecycle requires manual resolution for tasks: "
                    + ", ".join(sorted(manual_resolution))
                ),
                recommendation="inspect workspaces and apply recover-workspace actions",
            )
        return RuntimeHealthCheck(
            check_id="workspace_lifecycle_integrity",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail=f"workspace lifecycle is healthy for {len(entries)} tracked task(s)",
        )

    def _runtime_check_operations_export(
        self,
        *,
        mission_id: str,
        operations_jsonl_path: Path | None,
    ) -> RuntimeHealthCheck:
        operation_count = len(self.get_operations(mission_id))
        if operations_jsonl_path is None:
            return RuntimeHealthCheck(
                check_id="operations_export_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail="operations export path is not configured without state repository",
                recommendation="enable --state-root or inject a custom operation exporter",
            )
        if operation_count > 0 and not operations_jsonl_path.exists():
            return RuntimeHealthCheck(
                check_id="operations_export_integrity",
                status=RuntimeHealthCheckStatus.WARN,
                severity=RuntimeHealthSeverity.WARNING,
                detail=(
                    "operations exist in memory but operations.jsonl is missing at "
                    f"{operations_jsonl_path}"
                ),
                recommendation="check exporter wiring and replay mission operations if needed",
            )
        if operations_jsonl_path.exists():
            return RuntimeHealthCheck(
                check_id="operations_export_integrity",
                status=RuntimeHealthCheckStatus.PASS,
                severity=RuntimeHealthSeverity.HEALTHY,
                detail=f"operations export file exists at {operations_jsonl_path}",
            )
        return RuntimeHealthCheck(
            check_id="operations_export_integrity",
            status=RuntimeHealthCheckStatus.PASS,
            severity=RuntimeHealthSeverity.HEALTHY,
            detail="no operations recorded yet; exporter file is not required",
        )

    @staticmethod
    def _runtime_health_summary(
        severity: RuntimeHealthSeverity,
        checks: tuple[RuntimeHealthCheck, ...],
    ) -> str:
        passed = sum(1 for check in checks if check.status == RuntimeHealthCheckStatus.PASS)
        warned = sum(1 for check in checks if check.status == RuntimeHealthCheckStatus.WARN)
        failed = sum(1 for check in checks if check.status == RuntimeHealthCheckStatus.FAIL)
        return (
            f"runtime health={severity.value}; "
            f"pass={passed}, warn={warned}, fail={failed}"
        )

    @staticmethod
    def _build_runtime_layout_entry(
        *,
        key: str,
        path: Path | None,
        category: RuntimeLayoutCategory,
        role: str,
        required_for_resume: bool,
    ) -> RuntimeLayoutEntry:
        return RuntimeLayoutEntry(
            key=key,
            path=str(path) if path is not None else None,
            category=category,
            role=role,
            required_for_resume=required_for_resume,
            exists=path.exists() if path is not None else None,
        )

    def _restore_persisted_state(self) -> None:
        if self._state_repository is None:
            return

        for state in self._state_repository.load_all():
            self._missions[state.mission.mission_id] = state.mission.model_copy(deep=True)
            self._records[state.mission.mission_id] = state.record.model_copy(deep=True)
            self._event_store.restore(
                state.mission.mission_id,
                tuple(event.model_copy(deep=True) for event in state.events),
            )
            self._observability_store.restore(
                state.mission.mission_id,
                tuple(record.model_copy(deep=True) for record in state.operations),
            )
            for artifact_record in state.artifacts:
                artifact_id = artifact_record.artifact.artifact_id
                if not self._artifact_store.exists(artifact_id):
                    self._artifact_store.put(artifact_record.artifact)
                if artifact_record.locked:
                    self._artifact_store.lock(artifact_id)

    def _persist_mission_state(self, mission_id: str) -> None:
        if self._state_repository is None:
            return

        mission = self._missions.get(mission_id)
        record = self._records.get(mission_id)
        if mission is None or record is None:
            return

        persisted_artifacts = tuple(
            self._artifact_store.get(artifact_id)
            for artifact_id in mission.artifact_ids
            if self._artifact_store.exists(artifact_id)
        )
        state = PersistedMissionState(
            mission=mission,
            record=record,
            events=self._event_store.list_events(mission_id),
            operations=self._observability_store.list_records(mission_id),
            artifacts=persisted_artifacts,
        )
        self._state_repository.save(state)

    def _record_operation_from_event(
        self,
        mission_id: str,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        try:
            entity, verb = event_type.split(":", 1)
        except ValueError:
            return
        if entity not in {"mission", "decision", "gate", "governance"}:
            return
        module = {
            "mission": "missions",
            "decision": "decision",
            "gate": "gates",
            "governance": "governance",
        }[entity]
        event_context = payload.get("_event_context")
        gate_id = None
        task_id = None
        trace_id = None
        if isinstance(event_context, dict):
            gate_id = self._coerce_optional_str(event_context.get("current_gate"))
            task_id = self._coerce_optional_str(event_context.get("task_id"))
            trace_id = self._coerce_optional_str(event_context.get("trace_id"))
        self._observability_store.append(
            mission_id=mission_id,
            module=module,
            entity=entity,
            verb=verb,
            status=self._operation_status_from_payload(payload),
            gate_id=gate_id,
            task_id=task_id,
            trace_id=trace_id,
            details=payload,
        )

    def _operation_status_from_payload(
        self,
        payload: dict[str, object],
    ) -> OperationStatus:
        for key in ("status", "verdict", "action"):
            mapped = self._map_status_value(self._coerce_optional_str(payload.get(key)))
            if mapped is not None:
                return mapped
        return OperationStatus.INFO

    @staticmethod
    def _map_status_value(value: str | None) -> OperationStatus | None:
        if value is None:
            return None
        if value in {"pass", "passed", "approved", "completed", "succeeded"}:
            return OperationStatus.SUCCEEDED
        if value in {"fail", "failed", "rejected", "abort", "aborted"}:
            return OperationStatus.FAILED
        if value == "blocked":
            return OperationStatus.BLOCKED
        if value == "pending":
            return OperationStatus.STARTED
        if value == "revise":
            return OperationStatus.INFO
        return None

    @staticmethod
    def _coerce_optional_str(value: object) -> str | None:
        if isinstance(value, str) and value:
            return value
        return None


MissionRecordNotFoundError = MissionNotFoundError
