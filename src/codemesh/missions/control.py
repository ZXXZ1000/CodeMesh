from __future__ import annotations

import json
from pathlib import Path

from codemesh.architecture import (
    ArchitectureService,
    ArchitectureViewpointCard,
    OssLeverageMemo,
)
from codemesh.artifacts import ArtifactEnvelope, ArtifactNotFoundError, ArtifactStore
from codemesh.decision import (
    DecisionBundle,
    DecisionService,
    GoalBrief,
    MissionBrief,
    OptionMemo,
    ProductDocument,
    StrategicIntent,
    StrategicViewpointCard,
    ViewpointCard,
)
from codemesh.execution import (
    WORKSPACE_TOMBSTONE_SUFFIX,
    CodexExecutor,
    ExecutionReport,
    ExecutionStatus,
    UnavailableExecutor,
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
    GoalAlignmentItem,
    RequirementCoverageItem,
    ReviewKind,
    ReviewStatus,
    RiskAssessmentItem,
    RiskSeverity,
    UpwardReviewChain,
    UpwardReviewLayer,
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
from codemesh.organization import OrganizationBlueprint, OrganizationService
from codemesh.planning import (
    ArchitectureDocument,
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
    ModuleDeliveryBundle,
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


_AUTOMATIC_SEND_BACK_DECIDER = "module_delivery_lead"
_AUTOMATIC_SEND_BACK_FAILURE_SOURCE_PREFIX = "module_send_back:"
_RETRY_WITH_GUIDANCE_ACTION = "retry_with_guidance"
_GATE_RELEVANT_INTERVENTION_ACTIONS = frozenset({"skip", "abort_branch"})


class MissionControlService:
    def __init__(
        self,
        *,
        artifact_store: ArtifactStore,
        architecture_service: ArchitectureService | None = None,
        mission_service: MissionService,
        decision_service: DecisionService,
        planning_service: PlanningService,
        workflow_service: MissionWorkflowService,
        governance_service: GovernanceService,
        qa_service: QAService,
        organization_service: OrganizationService | None = None,
        observability_store: ObservabilityStore | None = None,
        mission_orchestrator: MissionOrchestrator | None = None,
        gate_service: GateService | None = None,
        default_executor: CodexExecutor | None = None,
        state_repository: MissionStateRepository | None = None,
        workspace_root: str | Path | None = None,
        project_root: str | Path | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._architecture_service = architecture_service or ArchitectureService(planning_service)
        self._mission_service = mission_service
        self._decision_service = decision_service
        self._planning_service = planning_service
        self._workflow_service = workflow_service
        self._governance_service = governance_service
        self._organization_service = organization_service or OrganizationService()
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
            "strategic_intent",
            bundle.strategic_intent,
            produced_by="strategy_synthesizer",
        )
        mission = self._store_strategic_cards(mission, bundle)
        mission = self._store_artifact(
            mission,
            "mission_brief",
            bundle.mission_brief,
            produced_by="product_strategist",
        )
        mission = self._store_viewpoint_cards(mission, bundle)
        mission = self._store_artifact(
            mission,
            "product_document",
            bundle.product_document,
            produced_by="product_integrator",
        )
        mission = self._store_artifact(
            mission,
            "option_memo",
            bundle.option_memo,
            produced_by="product_integrator",
        )
        mission = self._store_gate_markdown(
            mission,
            artifact_id=f"gate_a_review_markdown:{mission.mission_id}",
            gate=GateName.GATE_A,
            markdown=self._render_gate_a_markdown(
                mission_id=mission.mission_id,
                strategic_intent=bundle.strategic_intent,
                strategic_cards=bundle.strategic_cards,
                product_document=bundle.product_document,
                brief=bundle.mission_brief,
                cards=bundle.cards,
                option_memo=bundle.option_memo,
                revision_comments=(),
            ),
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
                strategic_intent_id=f"strategic_intent:{mission.mission_id}",
                strategic_viewpoint_cards_id=f"strategic_viewpoint_cards:{mission.mission_id}",
                mission_brief_id=f"mission_brief:{mission.mission_id}",
                product_document_id=f"product_document:{mission.mission_id}",
                viewpoint_cards_id=f"viewpoint_cards:{mission.mission_id}",
                option_memo_id=f"option_memo:{mission.mission_id}",
                gate_a_markdown_id=f"gate_a_review_markdown:{mission.mission_id}",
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
            "strategy:converged",
            {
                "target_users": bundle.strategic_intent.target_users,
                "success_criteria_count": len(bundle.strategic_intent.success_criteria),
                "non_goal_count": len(bundle.strategic_intent.non_goals),
            },
        )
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

        if decision.gate == GateName.GATE_B and decision.action == GateAction.REVISE:
            return self._rebuild_after_gate_b_revision(
                mission,
                decision=decision,
                module=module,
                modules=modules,
            )

        if decision.gate == GateName.GATE_B and decision.action == GateAction.APPROVE:
            return self._advance_after_gate_b(
                mission,
                executor=executor,
            )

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
            summary=self._build_gate_summary(
                mission,
                gate,
                gate_snapshot.status.value,
                review_package=review_package,
            ),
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

    def get_goal_brief(self, mission_id: str) -> GoalBrief:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.goal_brief_id
        if artifact_id:
            try:
                content = self._get_artifact_content(artifact_id)
            except MissionArtifactError:
                content = None
            if content is not None:
                return GoalBrief.model_validate(content)
        return self.get_brief(mission_id).as_goal_brief()

    def get_strategic_intent(self, mission_id: str) -> StrategicIntent | None:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.strategic_intent_id
        if not artifact_id:
            return None
        try:
            content = self._get_artifact_content(artifact_id)
        except MissionArtifactError:
            return None
        return StrategicIntent.model_validate(content)

    def get_strategic_cards(
        self,
        mission_id: str,
    ) -> tuple[StrategicViewpointCard, ...]:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.strategic_viewpoint_cards_id
        if not artifact_id:
            return ()
        try:
            content = self._get_artifact_content(artifact_id)
        except MissionArtifactError:
            return ()
        cards = content.get("cards")
        if not isinstance(cards, list):
            raise MissionArtifactError(
                f"mission {mission_id!r} has invalid strategic_viewpoint_cards artifact"
            )
        return tuple(StrategicViewpointCard.model_validate(card) for card in cards)

    def get_organization_blueprint(self) -> OrganizationBlueprint:
        return self._organization_service.get_blueprint()

    def get_product_document(self, mission_id: str) -> ProductDocument:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.product_document_id
        if artifact_id:
            try:
                content = self._get_artifact_content(artifact_id)
            except MissionArtifactError:
                content = None
            if content is not None:
                return ProductDocument.model_validate(content)
        return self._decision_service.build_product_document(
            self.get_brief(mission_id),
            self.get_cards(mission_id),
            self.get_option_memo(mission_id),
        )

    def get_architecture_document(self, mission_id: str) -> ArchitectureDocument:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.architecture_document_id
        if artifact_id:
            try:
                return ArchitectureDocument.model_validate(self._get_artifact_content(artifact_id))
            except MissionArtifactError:
                pass
        if record.mission_snapshot.phase.value in {
            "architecting",
            "gate_b_pending",
            "planning",
            "executing",
            "governing",
            "completed",
        }:
            planned_modules = (
                record.planning_modules
                or self.get_option_memo(mission_id).modules
            )
            if planned_modules:
                return self._planning_service.build_architecture_document(
                    product_document=self.get_product_document(mission_id),
                    mission_brief=self.get_brief(mission_id),
                    option_memo=self.get_option_memo(mission_id),
                    modules=planned_modules,
                    product_document_ref=record.artifact_refs.product_document_id,
                    plan_template=record.planning_template,
                )
        raise MissionArtifactError(
            f"mission {mission_id!r} does not have an approved architecture document yet"
        )

    def get_architecture_cards(
        self,
        mission_id: str,
    ) -> tuple[ArchitectureViewpointCard, ...]:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.architecture_viewpoint_cards_id
        if not artifact_id:
            raise MissionArtifactError(
                f"mission {mission_id!r} does not have architecture viewpoint cards yet"
            )
        content = self._get_artifact_content(artifact_id)
        cards = content.get("cards")
        if not isinstance(cards, list):
            raise MissionArtifactError(
                f"mission {mission_id!r} has invalid architecture_viewpoint_cards artifact"
            )
        return tuple(ArchitectureViewpointCard.model_validate(card) for card in cards)

    def get_oss_leverage_memo(self, mission_id: str) -> OssLeverageMemo | None:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.oss_leverage_memo_id
        if not artifact_id:
            return None
        try:
            content = self._get_artifact_content(artifact_id)
        except MissionArtifactError:
            return None
        return OssLeverageMemo.model_validate(content)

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

    def get_brainstorm_markdown(self, mission_id: str) -> str:
        return self.get_gate_markdown(mission_id, GateName.GATE_A)

    def get_gate_markdown(self, mission_id: str, gate: GateName) -> str:
        record = self.get_mission(mission_id)
        if gate == GateName.GATE_A:
            artifact_id = record.artifact_refs.gate_a_markdown_id
        elif gate == GateName.GATE_B:
            artifact_id = record.artifact_refs.gate_b_markdown_id
        elif gate == GateName.GATE_C:
            review_package = self._build_gate_review_package(mission_id, gate)
            if not isinstance(review_package, GateCReviewPackage):
                raise MissionArtifactError(
                    f"mission {mission_id!r} has an invalid gate C review package"
                )
            return self._render_gate_c_markdown(
                mission_id=mission_id,
                review_package=review_package,
                current_gate=record.mission_snapshot.current_gate,
            )
        else:
            raise MissionArtifactError(
                f"gate markdown is not available for gate {gate.value!r}"
            )
        if not artifact_id:
            raise MissionArtifactError(
                f"mission {mission_id!r} does not have a markdown artifact for gate {gate.value!r}"
            )
        content = self._get_artifact_content(artifact_id)
        markdown = content.get("markdown")
        if not isinstance(markdown, str) or not markdown.strip():
            raise MissionArtifactError(
                f"mission {mission_id!r} has invalid markdown artifact for gate {gate.value!r}"
            )
        return markdown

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

    def get_module_delivery_bundles(self, mission_id: str) -> tuple[ModuleDeliveryBundle, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            ModuleDeliveryBundle.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in record.artifact_refs.module_delivery_bundle_ids
        )

    def get_repository_qa_report(self, mission_id: str) -> RepositoryQAReport:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.repository_qa_report_id
        content = self._get_artifact_content(artifact_id)
        return RepositoryQAReport.model_validate(content)

    def get_upward_review_chain(self, mission_id: str) -> UpwardReviewChain:
        record = self.get_mission(mission_id)
        return self._build_upward_review_chain(
            mission_id=mission_id,
            record=record,
        )

    def get_task_interventions(self, mission_id: str) -> tuple[TaskInterventionRecord, ...]:
        record = self.get_mission(mission_id)
        return tuple(
            intervention.model_copy(deep=True)
            for intervention in record.task_interventions
        )

    def _build_upward_review_chain(
        self,
        *,
        mission_id: str,
        record: MissionRecord,
    ) -> UpwardReviewChain:
        goal_brief = (
            self.get_goal_brief(mission_id)
            if record.artifact_refs.goal_brief_id is not None
            else None
        )
        product_document = (
            self.get_product_document(mission_id)
            if record.artifact_refs.product_document_id is not None
            else None
        )
        architecture_document = (
            self.get_architecture_document(mission_id)
            if record.artifact_refs.architecture_document_id is not None
            else None
        )
        task_contracts = (
            self.get_task_contracts(mission_id)
            if record.artifact_refs.task_contract_ids
            else ()
        )
        module_bundles = (
            self.get_module_delivery_bundles(mission_id)
            if record.artifact_refs.module_delivery_bundle_ids
            else ()
        )
        repository_report = (
            self.get_repository_qa_report(mission_id)
            if record.artifact_refs.repository_qa_report_id is not None
            else None
        )
        bundle_artifact_ids_by_branch = {
            bundle.branch_task_id: artifact_id
            for bundle, artifact_id in zip(
                module_bundles,
                record.artifact_refs.module_delivery_bundle_ids,
                strict=False,
            )
        }

        l4_review = self._build_planning_verification_layer(
            task_contracts=task_contracts,
            module_bundles=module_bundles,
            bundle_artifact_ids_by_branch=bundle_artifact_ids_by_branch,
            task_interventions=record.task_interventions,
        )
        l3_review = self._build_architecture_validation_layer(
            architecture_document=architecture_document,
            architecture_document_ref=record.artifact_refs.architecture_document_id,
            task_contracts=task_contracts,
            module_bundles=module_bundles,
            bundle_artifact_ids_by_branch=bundle_artifact_ids_by_branch,
            planning_review=l4_review,
        )
        l2_review = self._build_product_validation_layer(
            goal_brief=goal_brief,
            goal_brief_ref=record.artifact_refs.goal_brief_id,
            product_document=product_document,
            product_document_ref=record.artifact_refs.product_document_id,
            architecture_document=architecture_document,
            architecture_document_ref=record.artifact_refs.architecture_document_id,
            module_bundles=module_bundles,
            task_contracts=task_contracts,
            repository_report=repository_report,
            repository_report_ref=record.artifact_refs.repository_qa_report_id,
            acceptance=record.acceptance_summary,
            architecture_review=l3_review,
        )
        layers = (l4_review, l3_review, l2_review)
        blocking_layer_ids = tuple(
            layer.layer_id for layer in layers if layer.status != ReviewStatus.PASS
        )
        overall_status = next(
            (layer.status for layer in reversed(layers) if layer.status != ReviewStatus.PASS),
            ReviewStatus.PASS,
        )
        if overall_status == ReviewStatus.PASS:
            overall_summary = (
                "L4 verification and L3/L2 validation all passed against the approved "
                "strategic goal"
            )
        elif overall_status == ReviewStatus.BLOCKED:
            overall_summary = (
                "upward review chain is blocked because at least one layer still lacks "
                "complete delivery evidence"
            )
        else:
            overall_summary = (
                "upward review chain found validation mismatches against the approved "
                "product or architecture intent"
            )
        return UpwardReviewChain(
            overall_status=overall_status,
            overall_summary=overall_summary,
            blocking_layer_ids=blocking_layer_ids,
            layers=layers,
        )

    def _build_planning_verification_layer(
        self,
        *,
        task_contracts: tuple[TaskContract, ...],
        module_bundles: tuple[ModuleDeliveryBundle, ...],
        bundle_artifact_ids_by_branch: dict[str, str],
        task_interventions: tuple[TaskInterventionRecord, ...],
    ) -> UpwardReviewLayer:
        if not task_contracts:
            return UpwardReviewLayer(
                layer_id="L4",
                role="Planning/Contract Layer",
                review_kind=ReviewKind.VERIFICATION,
                status=ReviewStatus.BLOCKED,
                summary="planning verification is blocked because no task contracts exist yet",
                evidence=("task contract set is empty",),
                guidance=(
                    "complete Gate B approval and generate task contracts before asking for "
                    "upward verification",
                ),
            )
        if not module_bundles:
            return UpwardReviewLayer(
                layer_id="L4",
                role="Planning/Contract Layer",
                review_kind=ReviewKind.VERIFICATION,
                status=ReviewStatus.BLOCKED,
                summary=(
                    "planning verification is blocked because no module delivery bundles "
                    "have been produced yet"
                ),
                evidence=(
                    f"task contracts available: {len(task_contracts)}",
                    "module delivery bundles available: 0",
                ),
                guidance=(
                    "run L6 execution and L5 bundle composition before escalating to L4",
                ),
            )

        pass_count = sum(bundle.status == QAStatus.PASS for bundle in module_bundles)
        fail_count = sum(bundle.status == QAStatus.FAIL for bundle in module_bundles)
        blocked_count = sum(bundle.status == QAStatus.BLOCKED for bundle in module_bundles)
        non_pass_bundles = tuple(
            bundle for bundle in module_bundles if bundle.status != QAStatus.PASS
        )
        if blocked_count:
            status = ReviewStatus.BLOCKED
            summary = (
                "planning verification is blocked because one or more module delivery "
                "bundles still lack a clean verdict"
            )
        elif fail_count:
            status = ReviewStatus.FAIL
            summary = (
                "planning verification failed because one or more module delivery bundles "
                "did not satisfy their task contracts"
            )
        else:
            status = ReviewStatus.PASS
            summary = (
                "planning verification passed because every module delivery bundle "
                "satisfied its task contracts"
            )
        evidence = [
            f"task contracts reviewed: {len(task_contracts)}",
            (
                "module delivery bundles reviewed: "
                f"{len(module_bundles)} (pass={pass_count}, "
                f"fail={fail_count}, blocked={blocked_count})"
            ),
        ]
        for bundle in non_pass_bundles:
            evidence.append(
                f"{bundle.module}/{bundle.branch_task_id}: {bundle.summary}"
            )
        automatic_retries = tuple(
            intervention
            for intervention in task_interventions
            if intervention.action == _RETRY_WITH_GUIDANCE_ACTION
        )
        if automatic_retries:
            evidence.append(
                f"retry_with_guidance interventions active: {len(automatic_retries)}"
            )
        guidance = tuple(
            dict.fromkeys(
                item.strip()
                for item in (
                    *(
                        guidance_item
                        for bundle in non_pass_bundles
                        for guidance_item in bundle.send_back_guidance
                    ),
                    *(
                        intervention.guidance
                        for intervention in automatic_retries
                        if intervention.guidance
                    ),
                )
                if item is not None and item.strip()
            )
        )
        if status != ReviewStatus.PASS and not guidance:
            guidance = (
                "repair the affected module bundles and rerun planning verification",
            )
        artifact_refs = tuple(
            bundle_artifact_ids_by_branch[bundle.branch_task_id]
            for bundle in module_bundles
            if bundle.branch_task_id in bundle_artifact_ids_by_branch
        )
        return UpwardReviewLayer(
            layer_id="L4",
            role="Planning/Contract Layer",
            review_kind=ReviewKind.VERIFICATION,
            status=status,
            summary=summary,
            evidence=tuple(evidence),
            guidance=guidance,
            artifact_refs=artifact_refs,
        )

    def _build_architecture_validation_layer(
        self,
        *,
        architecture_document: ArchitectureDocument | None,
        architecture_document_ref: str | None,
        task_contracts: tuple[TaskContract, ...],
        module_bundles: tuple[ModuleDeliveryBundle, ...],
        bundle_artifact_ids_by_branch: dict[str, str],
        planning_review: UpwardReviewLayer,
    ) -> UpwardReviewLayer:
        if architecture_document is None:
            return UpwardReviewLayer(
                layer_id="L3",
                role="Architecture Layer",
                review_kind=ReviewKind.VALIDATION,
                status=ReviewStatus.BLOCKED,
                summary=(
                    "architecture validation is blocked because no approved "
                    "architecture document is available"
                ),
                evidence=("architecture document is missing",),
                guidance=("finish Gate B approval before asking L3 to validate delivery",),
            )

        approved_modules = {
            module.module for module in architecture_document.module_responsibilities
        }
        delivered_modules = {
            bundle.module for bundle in module_bundles
        } or {
            contract.module for contract in task_contracts
        }
        off_architecture_modules = tuple(sorted(delivered_modules - approved_modules))
        non_pass_modules = tuple(
            sorted(
                {
                    bundle.module
                    for bundle in module_bundles
                    if bundle.status != QAStatus.PASS
                }
            )
        )
        if off_architecture_modules:
            status = ReviewStatus.FAIL
            summary = (
                "architecture validation failed because execution escaped the approved "
                "architecture module boundary"
            )
        elif planning_review.status == ReviewStatus.BLOCKED:
            status = ReviewStatus.BLOCKED
            summary = (
                "architecture validation is blocked because L4 verification has not "
                "finished cleanly"
            )
        elif planning_review.status == ReviewStatus.FAIL:
            status = ReviewStatus.FAIL
            summary = (
                "architecture validation failed because L4 already found contract "
                "breakage in delivered modules"
            )
        else:
            status = ReviewStatus.PASS
            summary = (
                "architecture validation passed because delivery stayed inside the "
                "approved architecture modules"
            )
        evidence = [
            "approved architecture modules: "
            + (", ".join(sorted(approved_modules)) if approved_modules else "none"),
            "delivered modules: "
            + (", ".join(sorted(delivered_modules)) if delivered_modules else "none"),
        ]
        if off_architecture_modules:
            evidence.append(
                "off-architecture modules detected: " + ", ".join(off_architecture_modules)
            )
        if non_pass_modules:
            evidence.append(
                "modules with non-pass delivery bundles: " + ", ".join(non_pass_modules)
            )
        guidance_items: list[str] = []
        if off_architecture_modules:
            guidance_items.append(
                "regenerate the task tree so execution only covers approved architecture modules: "
                + ", ".join(off_architecture_modules)
            )
        if planning_review.status != ReviewStatus.PASS:
            guidance_items.extend(planning_review.guidance)
        if planning_review.status == ReviewStatus.FAIL and non_pass_modules:
            guidance_items.append(
                "re-plan the affected modules inside the approved architecture boundary: "
                + ", ".join(non_pass_modules)
            )
        artifact_refs = tuple(
            dict.fromkeys(
                ref
                for ref in (
                    architecture_document_ref,
                    *(
                        bundle_artifact_ids_by_branch.get(bundle.branch_task_id)
                        for bundle in module_bundles
                    ),
                )
                if ref
            )
        )
        return UpwardReviewLayer(
            layer_id="L3",
            role="Architecture Layer",
            review_kind=ReviewKind.VALIDATION,
            status=status,
            summary=summary,
            evidence=tuple(evidence),
            guidance=tuple(dict.fromkeys(item for item in guidance_items if item)),
            artifact_refs=artifact_refs,
        )

    def _build_product_validation_layer(
        self,
        *,
        goal_brief: GoalBrief | None,
        goal_brief_ref: str | None,
        product_document: ProductDocument | None,
        product_document_ref: str | None,
        architecture_document: ArchitectureDocument | None,
        architecture_document_ref: str | None,
        module_bundles: tuple[ModuleDeliveryBundle, ...],
        task_contracts: tuple[TaskContract, ...],
        repository_report: RepositoryQAReport | None,
        repository_report_ref: str | None,
        acceptance: AcceptanceSummary,
        architecture_review: UpwardReviewLayer,
    ) -> UpwardReviewLayer:
        if goal_brief is None or product_document is None:
            return UpwardReviewLayer(
                layer_id="L2",
                role="Product Layer",
                review_kind=ReviewKind.VALIDATION,
                status=ReviewStatus.BLOCKED,
                summary=(
                    "product validation is blocked because the approved goal "
                    "or product document is missing"
                ),
                evidence=("goal brief or product document is missing",),
                guidance=(
                    "restore the approved goal and product documents before asking "
                    "L2 to validate delivery",
                ),
            )

        delivered_modules = {
            bundle.module for bundle in module_bundles
        } or {
            contract.module for contract in task_contracts
        }
        approved_product_modules = set(product_document.recommended_modules)
        off_product_modules = tuple(sorted(delivered_modules - approved_product_modules))
        goal_mismatches: list[str] = []
        if product_document.goal != goal_brief.goal:
            goal_mismatches.append("product goal diverged from goal brief")
        if architecture_document is not None and architecture_document.goal != goal_brief.goal:
            goal_mismatches.append("architecture goal diverged from goal brief")

        if goal_mismatches or off_product_modules:
            status = ReviewStatus.FAIL
            summary = (
                "product validation failed because delivery no longer cleanly matches "
                "the approved strategic goal"
            )
        elif architecture_review.status == ReviewStatus.BLOCKED:
            status = ReviewStatus.BLOCKED
            summary = (
                "product validation is blocked because L3 architecture validation has "
                "not finished cleanly"
            )
        elif architecture_review.status == ReviewStatus.FAIL:
            status = ReviewStatus.FAIL
            summary = (
                "product validation failed because lower-layer validation already broke "
                "the approved product plan"
            )
        elif repository_report is not None and repository_report.status == QAStatus.BLOCKED:
            status = ReviewStatus.BLOCKED
            summary = (
                "product validation is blocked because repository-level QA evidence is incomplete"
            )
        elif acceptance.accepted:
            status = ReviewStatus.PASS
            summary = (
                "product validation passed because delivery still satisfies the approved "
                "goal brief and acceptance evidence"
            )
        elif repository_report is not None and repository_report.status == QAStatus.FAIL:
            status = ReviewStatus.FAIL
            summary = (
                "product validation failed because repository-level QA broke the approved "
                "delivery outcome"
            )
        elif any(bundle.status == QAStatus.BLOCKED for bundle in module_bundles):
            status = ReviewStatus.BLOCKED
            summary = (
                "product validation is blocked because one or more module delivery bundles "
                "are still blocked"
            )
        else:
            status = ReviewStatus.FAIL
            summary = (
                "product validation failed because acceptance evidence no longer proves "
                "the original goal was met"
            )

        evidence = [
            f"strategic goal: {goal_brief.goal}",
            f"product goal: {product_document.goal}",
            (
                f"architecture goal: {architecture_document.goal}"
                if architecture_document is not None
                else "architecture goal: unavailable"
            ),
            "product approved modules: "
            + (", ".join(sorted(approved_product_modules)) if approved_product_modules else "none"),
            "delivered modules: "
            + (", ".join(sorted(delivered_modules)) if delivered_modules else "none"),
            f"acceptance ready: {'yes' if acceptance.accepted else 'no'}",
        ]
        if repository_report is not None:
            evidence.append(f"repository qa status: {repository_report.status.value}")
        if acceptance.notes:
            evidence.append("acceptance notes: " + " | ".join(acceptance.notes))
        if goal_mismatches:
            evidence.append("goal mismatches: " + "; ".join(goal_mismatches))
        if off_product_modules:
            evidence.append(
                "off-product modules detected: " + ", ".join(off_product_modules)
            )

        guidance_items: list[str] = []
        if goal_mismatches:
            guidance_items.append(
                "realign product and architecture goals before allowing execution to continue"
            )
        if off_product_modules:
            guidance_items.append(
                "remove or explicitly re-approve off-product delivery modules: "
                + ", ".join(off_product_modules)
            )
        if architecture_review.status != ReviewStatus.PASS:
            guidance_items.extend(architecture_review.guidance)
        if not acceptance.accepted:
            guidance_items.append(
                "keep the send-back loop active until delivery evidence "
                "satisfies the approved acceptance criteria"
            )

        artifact_refs = tuple(
            dict.fromkeys(
                ref
                for ref in (
                    goal_brief_ref,
                    product_document_ref,
                    architecture_document_ref,
                    repository_report_ref,
                )
                if ref
            )
        )
        return UpwardReviewLayer(
            layer_id="L2",
            role="Product Layer",
            review_kind=ReviewKind.VALIDATION,
            status=status,
            summary=summary,
            evidence=tuple(evidence),
            guidance=tuple(dict.fromkeys(item for item in guidance_items if item)),
            artifact_refs=artifact_refs,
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
                managed_paths=tuple(
                    dict.fromkeys(
                        (
                            *contract.filesystem_scope.owned_paths,
                            *contract.docs,
                        )
                    )
                ),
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
        if normalized_action not in {
            "skip",
            "abort_branch",
            _RETRY_WITH_GUIDANCE_ACTION,
        }:
            raise MissionControlError(
                f"unsupported task intervention action {action!r}; "
                "expected skip, abort_branch, or retry_with_guidance"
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
        elif normalized_action == "abort_branch":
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
        else:
            waived_task_ids = ()
            blocked_task_ids = ()

        intervention = TaskInterventionRecord(
            action=normalized_action,
            task_id=task_id,
            branch_task_id=branch_task_id,
            waived_task_ids=waived_task_ids,
            blocked_task_ids=blocked_task_ids,
            guidance=guidance,
            decided_by=decided_by,
        )
        retained_interventions = tuple(
            existing
            for existing in record.task_interventions
            if not (
                existing.action == _RETRY_WITH_GUIDANCE_ACTION
                and existing.decided_by == _AUTOMATIC_SEND_BACK_DECIDER
                and existing.branch_task_id == branch_task_id
            )
        )
        updated_interventions = (*retained_interventions, intervention)

        active_mission = mission
        ready_for_gate_b = self._ready_for_gate_b_with_interventions(
            mission_id=mission_id,
            task_tree=task_tree,
            contracts=contracts,
            interventions=updated_interventions,
        )
        gate_b_opened = False
        if (
            normalized_action in _GATE_RELEVANT_INTERVENTION_ACTIONS
            and ready_for_gate_b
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
                {"gate_id": GateName.GATE_C.value},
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

        gate_relevant_interventions = tuple(
            intervention
            for intervention in interventions
            if intervention.action in _GATE_RELEVANT_INTERVENTION_ACTIONS
        )
        waived_task_ids = {
            task_id
            for intervention in gate_relevant_interventions
            for task_id in intervention.waived_task_ids
        }
        blocked_task_ids = {
            task_id
            for intervention in gate_relevant_interventions
            for task_id in intervention.blocked_task_ids
        }
        aborted_branch_ids = {
            intervention.branch_task_id
            for intervention in gate_relevant_interventions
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
        if action in _GATE_RELEVANT_INTERVENTION_ACTIONS:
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

    def _refresh_automatic_module_send_backs(
        self,
        *,
        mission: Mission,
        record: MissionRecord,
        module_delivery_bundles: tuple[ModuleDeliveryBundle, ...],
        bundle_artifact_ids: tuple[str, ...],
    ) -> MissionRecord:
        retained_interventions = tuple(
            intervention
            for intervention in record.task_interventions
            if not (
                intervention.action == _RETRY_WITH_GUIDANCE_ACTION
                and intervention.decided_by == _AUTOMATIC_SEND_BACK_DECIDER
            )
        )
        new_interventions: list[TaskInterventionRecord] = []
        for bundle, bundle_artifact_id in zip(
            module_delivery_bundles,
            bundle_artifact_ids,
            strict=False,
        ):
            if bundle.status == QAStatus.PASS:
                continue
            blocked_task_ids = tuple(
                dict.fromkeys(
                    delivery.task_id
                    for delivery in bundle.child_deliveries
                    if (
                        delivery.execution_status not in {None, ExecutionStatus.SUCCEEDED}
                        or delivery.qa_status not in {None, QAStatus.PASS}
                    )
                )
            )
            guidance = (
                "; ".join(bundle.send_back_guidance)
                or bundle.blocked_reason
                or bundle.summary
            )
            new_interventions.append(
                TaskInterventionRecord(
                    action=_RETRY_WITH_GUIDANCE_ACTION,
                    task_id=bundle.branch_task_id,
                    branch_task_id=bundle.branch_task_id,
                    waived_task_ids=(),
                    blocked_task_ids=blocked_task_ids,
                    guidance=guidance,
                    decided_by=_AUTOMATIC_SEND_BACK_DECIDER,
                )
            )
            self._record_event(
                mission.mission_id,
                "module:sent_back",
                {
                    "module": bundle.module,
                    "branch_task_id": bundle.branch_task_id,
                    "status": bundle.status.value,
                    "artifact_id": bundle_artifact_id,
                    "blocked_task_ids": blocked_task_ids,
                    "guidance": guidance,
                    "review_findings": bundle.review_findings,
                },
                phase=mission.phase.value,
                status=bundle.status.value,
                task_id=bundle.branch_task_id,
                artifact_id=bundle_artifact_id,
            )
        notes = tuple(
            note
            for note in record.acceptance_summary.notes
            if not note.startswith("automatic send-back:")
        )
        if new_interventions:
            notes = (
                *notes,
                "automatic send-back: "
                f"{len(new_interventions)} module bundle(s) requested retry_with_guidance",
            )
        return record.model_copy(
            update={
                "task_interventions": (*retained_interventions, *new_interventions),
                "acceptance_summary": record.acceptance_summary.model_copy(
                    update={"notes": notes}
                ),
            }
        )

    def _refresh_governance_from_module_send_backs(
        self,
        *,
        record: MissionRecord,
        module_delivery_bundles: tuple[ModuleDeliveryBundle, ...],
        bundle_artifact_ids: tuple[str, ...],
    ) -> MissionRecord:
        retained_failures = tuple(
            failure
            for failure in record.governance_summary.failures
            if not failure.source.startswith(_AUTOMATIC_SEND_BACK_FAILURE_SOURCE_PREFIX)
        )
        new_failures = []
        for bundle, bundle_artifact_id in zip(
            module_delivery_bundles,
            bundle_artifact_ids,
            strict=False,
        ):
            if bundle.status == QAStatus.PASS:
                continue
            unresolved_risks = tuple(
                dict.fromkeys(
                    item.strip()
                    for item in (
                        *bundle.review_findings,
                        *bundle.send_back_guidance,
                        *((bundle.blocked_reason,) if bundle.blocked_reason else ()),
                        *((bundle.summary,) if bundle.summary else ()),
                    )
                    if item is not None and item.strip()
                )
            )
            summary_detail = (
                bundle.blocked_reason
                or "; ".join(bundle.send_back_guidance)
                or "; ".join(bundle.review_findings)
                or bundle.summary
            )
            summary = f"module {bundle.module} requested send-back"
            if summary_detail:
                summary = f"{summary}: {summary_detail}"
            new_failures.append(
                self._governance_service.record_failure(
                    source=(
                        f"{_AUTOMATIC_SEND_BACK_FAILURE_SOURCE_PREFIX}"
                        f"{bundle.branch_task_id}"
                    ),
                    summary=summary,
                    retry_directive=_RETRY_WITH_GUIDANCE_ACTION,
                    unresolved_risks=unresolved_risks,
                    artifact_refs=tuple(
                        ref
                        for ref in (
                            bundle_artifact_id,
                            bundle.branch_acceptance_report_id,
                        )
                        if ref is not None
                    ),
                )
            )
        updated_governance = record.governance_summary.model_copy(
            update={"failures": (*retained_failures, *new_failures)}
        )
        return record.model_copy(update={"governance_summary": updated_governance})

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
        del executor
        previous_phase = mission.phase.value
        brief = self.get_brief(mission.mission_id)
        product_document = self.get_product_document(mission.mission_id)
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

        architecture_bundle = self._architecture_service.build_bundle(
            product_document=product_document,
            mission_brief=brief,
            option_memo=memo,
            modules=planned_modules,
            product_document_ref=existing_record.artifact_refs.product_document_id,
            plan_template=existing_record.planning_template,
        )
        architecture_document_id = f"architecture_document:{mission.mission_id}"
        architecture_cards_id = f"architecture_viewpoint_cards:{mission.mission_id}"
        oss_leverage_memo_id = f"oss_leverage_memo:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=architecture_document_id,
            model=architecture_bundle.architecture_document,
            produced_by="architect",
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=oss_leverage_memo_id,
            model=architecture_bundle.oss_leverage_memo,
            produced_by="open_source_leverage_analyst",
        )
        mission = self._store_architecture_cards_with_id(
            mission,
            artifact_id=architecture_cards_id,
            cards=architecture_bundle.cards,
        )
        goal_brief_preview = self._build_goal_brief_from_approved_docs(
            brief=brief,
            product_document=product_document,
            architecture_document=architecture_bundle.architecture_document,
        )
        gate_b_checklist = self._build_gate_b_checklist(
            mission_id=mission.mission_id,
            product_document=product_document,
            architecture_document=architecture_bundle.architecture_document,
            brief=brief,
            option_memo=memo,
            goal_brief_preview=goal_brief_preview,
            cards=architecture_bundle.cards,
        )
        gate_b_markdown_id = f"gate_b_review_markdown:{mission.mission_id}"
        mission = self._store_gate_markdown(
            mission,
            artifact_id=gate_b_markdown_id,
            gate=GateName.GATE_B,
            markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=architecture_bundle.oss_leverage_memo,
                architecture_document=architecture_bundle.architecture_document,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=architecture_bundle.cards,
                gate_b_checklist=gate_b_checklist,
            ),
        )
        mission = self._mission_service.open_gate(mission, GateName.GATE_B)
        self._missions[mission.mission_id] = mission
        self._record_phase_changed(mission, previous_phase=previous_phase)
        self._record_event(
            mission.mission_id,
            "architecture:converged",
            {
                "modules": planned_modules,
                "interface_contracts": len(
                    architecture_bundle.architecture_document.interface_contracts
                ),
                "boundary_rules": len(architecture_bundle.architecture_document.boundary_rules),
            },
        )
        self._record_event(
            mission.mission_id,
            "gate:pending",
            {"gate_id": GateName.GATE_B.value},
        )
        record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "planning_modules": planned_modules,
                "acceptance_summary": AcceptanceSummary(
                    accepted=False,
                    notes=("awaiting Gate B architecture approval",),
                ),
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "architecture_document_id": architecture_document_id,
                        "architecture_viewpoint_cards_id": architecture_cards_id,
                        "oss_leverage_memo_id": oss_leverage_memo_id,
                        "gate_b_markdown_id": gate_b_markdown_id,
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

        strategic_intent_artifact_id = self._decision_revision_artifact_id(
            "strategic_intent",
            mission.mission_id,
            revision_iteration,
        )
        strategic_cards_artifact_id = self._decision_revision_artifact_id(
            "strategic_viewpoint_cards",
            mission.mission_id,
            revision_iteration,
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
        product_document_artifact_id = self._decision_revision_artifact_id(
            "product_document",
            mission.mission_id,
            revision_iteration,
        )
        markdown_artifact_id = self._decision_revision_artifact_id(
            "gate_a_review_markdown",
            mission.mission_id,
            revision_iteration,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=strategic_intent_artifact_id,
            model=regenerated_bundle.strategic_intent,
            produced_by="strategy_synthesizer",
        )
        mission = self._store_strategic_cards_with_id(
            mission,
            artifact_id=strategic_cards_artifact_id,
            bundle=regenerated_bundle,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=brief_artifact_id,
            model=regenerated_bundle.mission_brief,
            produced_by="product_strategist",
        )
        mission = self._store_viewpoint_cards_with_id(
            mission,
            artifact_id=cards_artifact_id,
            bundle=regenerated_bundle,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=product_document_artifact_id,
            model=regenerated_bundle.product_document,
            produced_by="product_integrator",
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=memo_artifact_id,
            model=regenerated_bundle.option_memo,
            produced_by="product_integrator",
        )
        mission = self._store_gate_markdown(
            mission,
            artifact_id=markdown_artifact_id,
            gate=GateName.GATE_A,
            markdown=self._render_gate_a_markdown(
                mission_id=mission.mission_id,
                strategic_intent=regenerated_bundle.strategic_intent,
                strategic_cards=regenerated_bundle.strategic_cards,
                product_document=regenerated_bundle.product_document,
                brief=regenerated_bundle.mission_brief,
                cards=regenerated_bundle.cards,
                option_memo=regenerated_bundle.option_memo,
                revision_comments=revision_comments,
            ),
        )
        previous_phase = mission.phase.value
        mission = self._mission_service.open_gate(mission, GateName.GATE_A)
        self._missions[mission.mission_id] = mission
        self._record_phase_changed(mission, previous_phase=previous_phase)
        self._record_event(
            mission.mission_id,
            "strategy:reconverged",
            {
                "reason": "gate_a_revise",
                "revision_iteration": revision_iteration,
                "latest_revision": revision_comments[-1] if revision_comments else None,
                "revision_comments": revision_comments,
                "target_users": regenerated_bundle.strategic_intent.target_users,
            },
        )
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
                        "strategic_intent_id": strategic_intent_artifact_id,
                        "strategic_viewpoint_cards_id": strategic_cards_artifact_id,
                        "mission_brief_id": brief_artifact_id,
                        "product_document_id": product_document_artifact_id,
                        "viewpoint_cards_id": cards_artifact_id,
                        "option_memo_id": memo_artifact_id,
                        "gate_a_markdown_id": markdown_artifact_id,
                    }
                ),
            }
        )
        self._records[mission.mission_id] = updated_record
        self._persist_mission_state(mission.mission_id)
        return updated_record.model_copy(deep=True)

    def _rebuild_after_gate_b_revision(
        self,
        mission: Mission,
        *,
        decision: GateDecision,
        module: str | None,
        modules: tuple[str, ...] | None,
    ) -> MissionRecord:
        del decision
        existing_record = self.get_mission(mission.mission_id)
        brief = self.get_brief(mission.mission_id)
        product_document = self.get_product_document(mission.mission_id)
        memo = self.get_option_memo(mission.mission_id)
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
        planned_modules = (
            requested_modules
            or existing_record.planning_modules
            or memo.modules
        )
        if not planned_modules:
            raise MissionControlError("mission option memo does not define any modules")

        revision_comments = self._collect_gate_revision_comments(mission, GateName.GATE_B)
        revision_iteration = len(revision_comments)
        regenerated_bundle = self._architecture_service.build_bundle(
            product_document=product_document,
            mission_brief=brief,
            option_memo=memo,
            modules=planned_modules,
            product_document_ref=existing_record.artifact_refs.product_document_id,
            plan_template=existing_record.planning_template,
            revision_comments=revision_comments,
        )
        architecture_document_artifact_id = self._decision_revision_artifact_id(
            "architecture_document",
            mission.mission_id,
            revision_iteration,
        )
        architecture_cards_artifact_id = self._decision_revision_artifact_id(
            "architecture_viewpoint_cards",
            mission.mission_id,
            revision_iteration,
        )
        oss_leverage_memo_artifact_id = self._decision_revision_artifact_id(
            "oss_leverage_memo",
            mission.mission_id,
            revision_iteration,
        )
        markdown_artifact_id = self._decision_revision_artifact_id(
            "gate_b_review_markdown",
            mission.mission_id,
            revision_iteration,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=architecture_document_artifact_id,
            model=regenerated_bundle.architecture_document,
            produced_by="architect",
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=oss_leverage_memo_artifact_id,
            model=regenerated_bundle.oss_leverage_memo,
            produced_by="open_source_leverage_analyst",
        )
        mission = self._store_architecture_cards_with_id(
            mission,
            artifact_id=architecture_cards_artifact_id,
            cards=regenerated_bundle.cards,
        )
        goal_brief_preview = self._build_goal_brief_from_approved_docs(
            brief=brief,
            product_document=product_document,
            architecture_document=regenerated_bundle.architecture_document,
        )
        gate_b_checklist = self._build_gate_b_checklist(
            mission_id=mission.mission_id,
            product_document=product_document,
            architecture_document=regenerated_bundle.architecture_document,
            brief=brief,
            option_memo=memo,
            goal_brief_preview=goal_brief_preview,
            cards=regenerated_bundle.cards,
        )
        mission = self._store_gate_markdown(
            mission,
            artifact_id=markdown_artifact_id,
            gate=GateName.GATE_B,
            markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=regenerated_bundle.oss_leverage_memo,
                architecture_document=regenerated_bundle.architecture_document,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=regenerated_bundle.cards,
                gate_b_checklist=gate_b_checklist,
            ),
        )
        previous_phase = mission.phase.value
        mission = self._mission_service.open_gate(mission, GateName.GATE_B)
        self._missions[mission.mission_id] = mission
        self._record_phase_changed(mission, previous_phase=previous_phase)
        self._record_event(
            mission.mission_id,
            "architecture:reconverged",
            {
                "reason": "gate_b_revise",
                "revision_iteration": revision_iteration,
                "latest_revision": revision_comments[-1] if revision_comments else None,
                "revision_comments": revision_comments,
                "modules": planned_modules,
            },
        )
        self._record_event(
            mission.mission_id,
            "gate:pending",
            {"gate_id": GateName.GATE_B.value},
        )

        updated_record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "planning_modules": planned_modules,
                "acceptance_summary": AcceptanceSummary(
                    accepted=False,
                    notes=("awaiting Gate B approval after architecture revision",),
                ),
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "architecture_document_id": architecture_document_artifact_id,
                        "architecture_viewpoint_cards_id": architecture_cards_artifact_id,
                        "oss_leverage_memo_id": oss_leverage_memo_artifact_id,
                        "goal_brief_id": None,
                        "task_tree_id": None,
                        "task_contract_ids": (),
                        "execution_report_ids": (),
                        "qa_report_ids": (),
                        "branch_acceptance_report_ids": (),
                        "module_delivery_bundle_ids": (),
                        "repository_qa_report_id": None,
                        "gate_b_markdown_id": markdown_artifact_id,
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

    def _build_goal_brief_from_approved_docs(
        self,
        *,
        brief: MissionBrief,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
    ) -> GoalBrief:
        risk_boundaries = tuple(
            dict.fromkeys(
                (
                    *brief.risk_boundaries,
                    *product_document.key_risks,
                    *architecture_document.implementation_constraints,
                    *(rule.rule for rule in architecture_document.boundary_rules),
                )
            )
        )
        in_scope = tuple(
            dict.fromkeys(
                (
                    *product_document.in_scope,
                    *(
                        f"approved module: {module}"
                        for module in architecture_document.recommended_modules
                    ),
                )
            )
        )
        return GoalBrief(
            goal=product_document.goal,
            in_scope=in_scope,
            out_of_scope=product_document.out_of_scope,
            acceptance_criteria=product_document.acceptance_criteria,
            risk_boundaries=risk_boundaries,
            coding_profile=brief.coding_profile,
        )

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

    def _advance_after_gate_b(
        self,
        mission: Mission,
        *,
        executor: CodexExecutor | None,
    ) -> MissionRecord:
        previous_phase = mission.phase.value
        existing_record = self.get_mission(mission.mission_id)
        brief = self.get_brief(mission.mission_id)
        product_document = self.get_product_document(mission.mission_id)
        memo = self.get_option_memo(mission.mission_id)
        architecture_document = self.get_architecture_document(mission.mission_id)
        planned_modules = (
            existing_record.planning_modules
            or architecture_document.recommended_modules
            or memo.modules
        )
        if not planned_modules:
            raise MissionControlError("approved architecture does not define any modules")

        goal_brief = self._build_goal_brief_from_approved_docs(
            brief=brief,
            product_document=product_document,
            architecture_document=architecture_document,
        )
        goal_brief_id = f"goal_brief:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=goal_brief_id,
            model=goal_brief,
            produced_by="goal_brief_compiler",
        )

        planned = self._workflow_service.plan_foundation(
            mission,
            modules=planned_modules,
            goal=goal_brief.goal,
            acceptance_criteria=goal_brief.acceptance_criteria,
            product_document_ref=existing_record.artifact_refs.product_document_id,
            goal_brief_ref=goal_brief_id,
            architecture_document=architecture_document,
            architecture_document_ref=existing_record.artifact_refs.architecture_document_id,
            plan_template=existing_record.planning_template,
        )
        task_contracts = planned.contracts
        workflow_summary = self._workflow_service.execute_foundation(
            planned.mission,
            contracts=task_contracts,
            executor=executor
            or self._default_executor
            or UnavailableExecutor(
                reason=(
                    "no real executor configured; pass executor or executor_command "
                    "before approving Gate B"
                )
            ),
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
        module_delivery_bundles = tuple(
            ModuleDeliveryBundle.model_validate(self._get_artifact_content(artifact_id))
            for artifact_id in workflow_summary.module_delivery_bundle_ids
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

        for bundle, bundle_artifact_id in zip(
            module_delivery_bundles,
            workflow_summary.module_delivery_bundle_ids,
            strict=False,
        ):
            self._record_event(
                mission.mission_id,
                (
                    "module:delivery_accepted"
                    if bundle.status.value == "pass"
                    else "module:delivery_rejected"
                ),
                {
                    "module": bundle.module,
                    "branch_id": bundle.branch_task_id,
                    "status": bundle.status.value,
                    "artifact_id": bundle_artifact_id,
                    "blocked_reason": bundle.blocked_reason,
                },
                phase=mission.phase.value,
                status=bundle.status.value,
                task_id=bundle.branch_task_id,
                artifact_id=bundle_artifact_id,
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
            if mission.current_gate is not None:
                self._record_event(
                    mission.mission_id,
                    "gate:pending",
                    {"gate_id": mission.current_gate.value},
                )

        acceptance_summary = AcceptanceSummary(
            accepted=workflow_summary.ready_for_gate_b,
            criteria=(
                *workflow_summary.module_delivery_bundle_ids,
                *(
                    (workflow_summary.repository_qa_report_id,)
                    if workflow_summary.repository_qa_report_id is not None
                    else ()
                ),
            ),
            notes=(
                "foundation workflow executed after Gate B architecture approval",
                (
                    "repository qa status: "
                    f"{workflow_summary.repository_qa_status.value}"
                    if workflow_summary.repository_qa_status is not None
                    else "repository qa status: skipped"
                ),
            ),
        )
        updated_record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "acceptance_summary": acceptance_summary,
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "goal_brief_id": goal_brief_id,
                        "task_tree_id": workflow_summary.task_tree_artifact_id,
                        "task_contract_ids": workflow_summary.task_contract_ids,
                        "execution_report_ids": workflow_summary.execution_report_ids,
                        "qa_report_ids": workflow_summary.qa_report_ids,
                        "branch_acceptance_report_ids": (
                            workflow_summary.branch_acceptance_report_ids
                        ),
                        "module_delivery_bundle_ids": (
                            workflow_summary.module_delivery_bundle_ids
                        ),
                        "repository_qa_report_id": workflow_summary.repository_qa_report_id,
                    }
                ),
            }
        )
        updated_record = self._refresh_automatic_module_send_backs(
            mission=mission,
            record=updated_record,
            module_delivery_bundles=module_delivery_bundles,
            bundle_artifact_ids=workflow_summary.module_delivery_bundle_ids,
        )
        updated_record = self._refresh_governance_from_module_send_backs(
            record=updated_record,
            module_delivery_bundles=module_delivery_bundles,
            bundle_artifact_ids=workflow_summary.module_delivery_bundle_ids,
        )
        self._records[mission.mission_id] = updated_record
        self._persist_mission_state(mission.mission_id)

        if not workflow_summary.ready_for_gate_b:
            return updated_record.model_copy(deep=True)
        return self._finalize_governance_after_execution(mission)

    def _finalize_governance_after_execution(self, mission: Mission) -> MissionRecord:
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
            summary="mission completed through approved architecture and execution flow",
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

    def _store_strategic_cards(self, mission: Mission, bundle: DecisionBundle) -> Mission:
        artifact_id = f"strategic_viewpoint_cards:{mission.mission_id}"
        return self._store_strategic_cards_with_id(
            mission,
            artifact_id=artifact_id,
            bundle=bundle,
        )

    def _store_strategic_cards_with_id(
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
                produced_by="strategy",
                content={
                    "cards": [
                        card.model_dump(mode="python")
                        for card in bundle.strategic_cards
                    ]
                },
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _store_architecture_cards_with_id(
        self,
        mission: Mission,
        *,
        artifact_id: str,
        cards: tuple[ArchitectureViewpointCard, ...],
    ) -> Mission:
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type="generic",
                produced_by="architecture",
                content={"cards": [card.model_dump(mode="python") for card in cards]},
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _store_gate_markdown(
        self,
        mission: Mission,
        *,
        artifact_id: str,
        gate: GateName,
        markdown: str,
    ) -> Mission:
        doc_path = self._write_markdown_doc(
            mission_id=mission.mission_id,
            artifact_id=artifact_id,
            markdown=markdown,
        )
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type="generic",
                produced_by="missions",
                content={
                    "gate": gate.value,
                    "format": "markdown",
                    "markdown": markdown,
                    "doc_path": doc_path,
                },
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _write_markdown_doc(
        self,
        *,
        mission_id: str,
        artifact_id: str,
        markdown: str,
    ) -> str | None:
        if self._state_repository is None:
            return None
        docs_dir = self._state_repository.mission_dir(mission_id) / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        filename = artifact_id.replace(":", "__") + ".md"
        doc_path = docs_dir / filename
        doc_path.write_text(markdown, encoding="utf-8")
        return str(doc_path)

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

    def _render_goal_brief_section(self, goal_brief: GoalBrief) -> list[str]:
        lines = [
            "## Goal Brief",
            f"- Goal: {goal_brief.goal}",
            "- In scope:",
        ]
        if goal_brief.in_scope:
            lines.extend(f"  - {item}" for item in goal_brief.in_scope)
        else:
            lines.append("  - none")
        lines.append("- Out of scope:")
        if goal_brief.out_of_scope:
            lines.extend(f"  - {item}" for item in goal_brief.out_of_scope)
        else:
            lines.append("  - none")
        lines.append("- Acceptance criteria:")
        if goal_brief.acceptance_criteria:
            lines.extend(f"  - {item}" for item in goal_brief.acceptance_criteria)
        else:
            lines.append("  - none")
        lines.append("- Risk boundaries:")
        if goal_brief.risk_boundaries:
            lines.extend(f"  - {item}" for item in goal_brief.risk_boundaries)
        else:
            lines.append("  - none")
        return lines

    def _render_product_document_section(
        self,
        product_document: ProductDocument,
    ) -> list[str]:
        lines = [
            "## Product Document",
            f"- Title: {product_document.title}",
            f"- Goal: {product_document.goal}",
            "",
            "### Problem Statement",
            product_document.problem_statement,
            "",
            "### Target Outcome",
            product_document.target_outcome,
            "",
            "### User Value",
            product_document.user_value,
            "",
            "### Recommended Path",
            f"- Option: {product_document.recommended_option}",
            (
                "- Modules: "
                + ", ".join(product_document.recommended_modules)
                if product_document.recommended_modules
                else "- Modules: none"
            ),
            f"- Rationale: {product_document.decision_rationale}",
        ]
        self._append_named_item_section(
            lines,
            title="In Scope",
            items=product_document.in_scope,
        )
        self._append_named_item_section(
            lines,
            title="Out of Scope",
            items=product_document.out_of_scope,
        )
        self._append_named_item_section(
            lines,
            title="Constraints",
            items=product_document.constraints,
        )
        self._append_named_item_section(
            lines,
            title="Deliverables",
            items=product_document.deliverables,
        )
        self._append_named_item_section(
            lines,
            title="Acceptance Criteria",
            items=product_document.acceptance_criteria,
        )
        self._append_named_item_section(
            lines,
            title="Key Risks",
            items=product_document.key_risks,
        )
        if product_document.revision_comments:
            self._append_named_item_section(
                lines,
                title="Human Revision Comments",
                items=product_document.revision_comments,
            )
        lines.extend(["", "### Viewpoint Summary"])
        if product_document.viewpoints:
            for viewpoint in product_document.viewpoints:
                lines.append(f"- {viewpoint.role.display_name}: {viewpoint.recommendation}")
        else:
            lines.append("- None")
        return lines

    def _render_architecture_document_section(
        self,
        architecture_document: ArchitectureDocument,
    ) -> list[str]:
        approved_product_modules = (
            architecture_document.approved_product_modules
            or architecture_document.recommended_modules
        )
        lines = [
            "## Architecture Document",
            f"- Title: {architecture_document.title}",
            f"- Goal: {architecture_document.goal}",
            (
                "- Approved product modules: "
                + ", ".join(approved_product_modules)
                if approved_product_modules
                else "- Approved product modules: none"
            ),
            (
                "- Execution modules: "
                + ", ".join(architecture_document.recommended_modules)
                if architecture_document.recommended_modules
                else "- Execution modules: none"
            ),
            f"- Decision rationale: {architecture_document.decision_rationale}",
        ]
        self._append_named_item_section(
            lines,
            title="Module Responsibilities",
            items=tuple(
                f"{module.module}: {module.responsibility}"
                for module in architecture_document.module_responsibilities
            ),
        )
        self._append_named_item_section(
            lines,
            title="Data Flow",
            items=tuple(
                (
                    f"{step.step}. {step.source} -> {step.target}: {step.description}"
                )
                for step in architecture_document.data_flow
            ),
        )
        self._append_named_item_section(
            lines,
            title="Interface Contracts",
            items=tuple(
                (
                    f"{contract.name}: {contract.producer} -> {contract.consumer} "
                    f"[{contract.contract_type}] {contract.description}"
                )
                for contract in architecture_document.interface_contracts
            ),
        )
        self._append_named_item_section(
            lines,
            title="Boundary Rules",
            items=tuple(
                f"{rule.rule} | rationale: {rule.rationale}"
                for rule in architecture_document.boundary_rules
            ),
        )
        self._append_named_item_section(
            lines,
            title="Task Decomposition Rules",
            items=architecture_document.task_decomposition_rules,
        )
        self._append_named_item_section(
            lines,
            title="Implementation Constraints",
            items=architecture_document.implementation_constraints,
        )
        self._append_named_item_section(
            lines,
            title="Review Synthesis",
            items=architecture_document.review_synthesis,
        )
        if architecture_document.approval_recommendation:
            lines.append(
                f"- Approval recommendation: {architecture_document.approval_recommendation}"
            )
        self._append_named_item_section(
            lines,
            title="Review Risks",
            items=architecture_document.review_risks,
        )
        return lines

    @staticmethod
    def _append_bullet_section(
        lines: list[str],
        *,
        title: str,
        items: tuple[str, ...],
    ) -> None:
        lines.extend(["", f"## {title}"])
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- None")

    @staticmethod
    def _append_named_item_section(
        lines: list[str],
        *,
        title: str,
        items: tuple[str, ...],
    ) -> None:
        lines.append(f"### {title}")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append("- None")

    @staticmethod
    def _append_consequence_section(
        lines: list[str],
        *,
        actions: tuple[tuple[str, tuple[str, ...]], ...],
    ) -> None:
        lines.extend(["", "## Consequences"])
        for action, bullets in actions:
            lines.append(f"### {action}")
            if bullets:
                lines.extend(f"- {item}" for item in bullets)
            else:
                lines.append("- None")

    def _render_gate_a_markdown(
        self,
        *,
        mission_id: str,
        strategic_intent: StrategicIntent | None,
        strategic_cards: tuple[StrategicViewpointCard, ...],
        product_document: ProductDocument,
        brief: MissionBrief,
        cards: tuple[ViewpointCard, ...],
        option_memo: OptionMemo,
        revision_comments: tuple[str, ...],
    ) -> str:
        goal_brief = brief.as_goal_brief()
        lines = [f"# Gate A Review - {mission_id}", ""]
        lines.extend(self._render_product_document_section(product_document))
        lines.append("")
        lines.extend(self._render_goal_brief_section(goal_brief))
        lines.append("")
        lines.extend(["## Strategic Anchor"])
        if strategic_intent is None:
            lines.append("- Strategic intent: unavailable for this mission snapshot.")
        else:
            self._append_bullet_section(
                lines,
                title="Intent",
                items=(
                    f"Goal: {strategic_intent.goal}",
                    f"Mission intent: {strategic_intent.mission_intent}",
                    f"User value: {strategic_intent.user_value}",
                    (
                        "Target users: "
                        + ", ".join(strategic_intent.target_users)
                        if strategic_intent.target_users
                        else "Target users: none"
                    ),
                ),
            )
            self._append_named_item_section(
                lines,
                title="Success Criteria",
                items=strategic_intent.success_criteria
                or ("No explicit strategic success criteria were recorded.",),
            )
            self._append_named_item_section(
                lines,
                title="Non-goals",
                items=strategic_intent.non_goals
                or ("No explicit strategic non-goals were recorded.",),
            )
            self._append_named_item_section(
                lines,
                title="Hard Constraints",
                items=strategic_intent.hard_constraints
                or ("No explicit strategic hard constraints were recorded.",),
            )
        self._append_bullet_section(
            lines,
            title="Decision Trace",
            items=(
                f"Recommended option: {option_memo.recommended_option}",
                f"Modules: {', '.join(option_memo.modules) if option_memo.modules else 'none'}",
                f"Rationale: {option_memo.rationale}",
                (
                    "Revision comments: " + " | ".join(revision_comments)
                    if revision_comments
                    else "Revision comments: none"
                ),
            ),
        )
        self._append_bullet_section(
            lines,
            title="Main Risks",
            items=option_memo.risks or ("No remaining decision risks were recorded.",),
        )
        lines.extend(["", "## Evidence", "### Strategic Roles"])
        for card in strategic_cards:
            role_label = card.role.display_name
            system_prompt = self._decision_service.get_strategic_system_prompt(card.role.value)
            lines.extend(
                [
                    f"### {role_label}",
                    "#### Role System Prompt",
                    "```text",
                    system_prompt,
                    "```",
                    "",
                    "#### Role Response",
                ]
            )
            if card.response_markdown and card.response_markdown.strip():
                lines.append(card.response_markdown.strip())
            else:
                lines.extend(
                    [
                        f"- Summary: {card.summary}",
                        f"- Position: {card.position or card.summary}",
                        f"- Proposal: {card.proposal or card.recommendation}",
                        (
                            "- Critical analysis: "
                            + (card.critical_analysis or "none")
                        ),
                        (
                            "- Convergence advice: "
                            + (card.convergence_advice or "none")
                        ),
                    ]
                )
                if card.implementation_path:
                    lines.append("- Implementation path:")
                    lines.extend(f"  - {step}" for step in card.implementation_path)
                evidence = tuple(item for item in card.evidence if item)
                if evidence:
                    lines.append("- Evidence:")
                    lines.extend(f"  - {item}" for item in evidence)
                risks = tuple(item for item in card.risks if item)
                if risks:
                    lines.append("- Risks:")
                    lines.extend(f"  - {item}" for item in risks)
            lines.append("")
        lines.extend(["", "### Product Roles"])
        for card in cards:
            role_label = card.role.display_name
            system_prompt = self._decision_service.get_system_prompt(card.role.value)
            lines.extend(
                [
                    f"### {role_label}",
                    "#### Role System Prompt",
                    "```text",
                    system_prompt,
                    "```",
                    "",
                    "#### Role Response",
                ]
            )
            if card.response_markdown and card.response_markdown.strip():
                lines.append(card.response_markdown.strip())
            else:
                lines.extend(
                    [
                        f"- Summary: {card.summary}",
                        f"- Position: {card.position or card.summary}",
                        f"- Proposal: {card.proposal or card.recommendation}",
                        (
                            "- Critical analysis: "
                            + (card.critical_analysis or "none")
                        ),
                        (
                            "- Convergence advice: "
                            + (card.convergence_advice or "none")
                        ),
                    ]
                )
                if card.implementation_path:
                    lines.append("- Implementation path:")
                    lines.extend(f"  - {step}" for step in card.implementation_path)
                evidence = tuple(item for item in card.evidence if item)
                if evidence:
                    lines.append("- Evidence:")
                    lines.extend(f"  - {item}" for item in evidence)
                risks = tuple(item for item in card.risks if item)
                if risks:
                    lines.append("- Risks:")
                    lines.extend(f"  - {item}" for item in risks)
            lines.append("")
        lines.extend(["", "## Decision Conclusion"])
        self._append_named_item_section(
            lines,
            title="Rejected Options",
            items=option_memo.rejected_options,
        )
        self._append_named_item_section(
            lines,
            title="Acceptance Targets",
            items=brief.acceptance_criteria,
        )
        self._append_consequence_section(
            lines,
            actions=(
                (
                    "approve",
                    (
                        "Lock this option memo in as the approved direction.",
                        "Advance the mission into planning and task decomposition.",
                    ),
                ),
                (
                    "revise",
                    (
                        "Keep the mission at Gate A.",
                        "Regenerate the brief and option memo from the human comments.",
                    ),
                ),
                (
                    "reject",
                    (
                        "Stop this direction from entering execution.",
                        "Require a new mission direction before continuing.",
                    ),
                ),
            ),
        )
        return "\n".join(lines).strip()

    def _render_gate_b_markdown(
        self,
        *,
        mission_id: str,
        product_document: ProductDocument,
        oss_leverage_memo: OssLeverageMemo | None,
        architecture_document: ArchitectureDocument,
        brief: MissionBrief,
        option_memo: OptionMemo,
        goal_brief_preview: GoalBrief,
        cards: tuple[ArchitectureViewpointCard, ...],
        gate_b_checklist: GateBChecklist,
    ) -> str:
        approved_product_modules, execution_modules, _ = self._gate_b_scope_modules(
            product_document=product_document,
            architecture_document=architecture_document,
            option_memo=option_memo,
        )
        ready_for_approval, blockers = self._evaluate_gate_b_readiness(gate_b_checklist)
        lines = [f"# Gate B Review - {mission_id}", ""]
        lines.extend(self._render_product_document_section(product_document))
        lines.append("")
        lines.extend(self._render_architecture_document_section(architecture_document))
        lines.append("")
        if oss_leverage_memo is not None:
            lines.extend(["## OSS Leverage Memo"])
            self._append_bullet_section(
                lines,
                title="Decision",
                items=(
                    f"Decision: {oss_leverage_memo.decision}",
                    f"Rationale: {oss_leverage_memo.rationale}",
                ),
            )
            self._append_named_item_section(
                lines,
                title="Candidate Components",
                items=oss_leverage_memo.candidate_components
                or ("No candidate components were recorded.",),
            )
            self._append_named_item_section(
                lines,
                title="License Risks",
                items=oss_leverage_memo.license_risks
                or ("No explicit license risks were recorded.",),
            )
            self._append_named_item_section(
                lines,
                title="Maturity Risks",
                items=oss_leverage_memo.maturity_risks
                or ("No explicit maturity risks were recorded.",),
            )
            self._append_named_item_section(
                lines,
                title="Extensibility Notes",
                items=oss_leverage_memo.extensibility_notes
                or ("No explicit extensibility notes were recorded.",),
            )
            lines.append("")
        lines.extend(self._render_goal_brief_section(goal_brief_preview))
        checklist_summary = (
            "Gate B approval readiness is derived from goal alignment, requirement "
            "coverage, and documentation checks."
        )
        self._append_bullet_section(
            lines,
            title="Current Conclusion",
            items=(
                "Architecture document ready for approval: "
                + ("yes" if ready_for_approval else "no"),
                f"Blocking checklist items: {len(blockers)}",
                f"Architecture viewpoints: {len(cards)}",
                "Approved product modules: "
                + (", ".join(approved_product_modules) if approved_product_modules else "none"),
                "Execution modules: "
                + (", ".join(execution_modules) if execution_modules else "none"),
                f"Interface contracts: {len(architecture_document.interface_contracts)}",
                f"Boundary rules: {len(architecture_document.boundary_rules)}",
            ),
        )
        self._append_bullet_section(
            lines,
            title="Why",
            items=(
                f"Recommended option: {option_memo.recommended_option}",
                "Approved product modules: "
                + (", ".join(approved_product_modules) if approved_product_modules else "none"),
                "Execution modules: "
                + (", ".join(execution_modules) if execution_modules else "none"),
                f"Mission acceptance targets: {len(brief.acceptance_criteria)}",
                checklist_summary,
            ),
        )
        risks = [item.risk for item in gate_b_checklist.risk_assessment]
        failing_docs = [
            item.item
            for item in gate_b_checklist.documentation_check
            if item.status != DocumentationStatus.PASS
        ]
        if failing_docs:
            risks.append("Documentation gaps remain in: " + ", ".join(failing_docs))
        if blockers:
            risks.append("Blocking checklist items remain in: " + ", ".join(blockers))
        if not risks:
            risks.append("No explicit delivery risks were recorded.")
        self._append_bullet_section(
            lines,
            title="Main Risks",
            items=tuple(risks),
        )
        self._append_named_item_section(
            lines,
            title="Checklist Blockers",
            items=blockers or ("No blocking checklist items remain.",),
        )
        lines.extend(["", "## Evidence"])
        self._append_named_item_section(
            lines,
            title="Goal Alignment",
            items=tuple(
                (
                    f"[{item.status.value}] {item.claim}"
                    + (f" | {' ; '.join(item.evidence)}" if item.evidence else "")
                )
                for item in gate_b_checklist.goal_alignment
            )
            or ("No goal alignment evidence was generated.",),
        )
        self._append_named_item_section(
            lines,
            title="Requirement Coverage",
            items=tuple(
                f"[{item.status.value}] {item.criterion}"
                + (f" | {' ; '.join(item.evidence)}" if item.evidence else "")
                for item in gate_b_checklist.requirement_coverage
            )
            or ("No explicit architecture coverage evidence was generated.",),
        )
        lines.extend(["### Architecture Roles"])
        for card in cards:
            lines.extend(
                [
                    f"#### {card.role.value}",
                    "```text",
                    self._architecture_service.get_system_prompt(card.role),
                    "```",
                ]
            )
            if card.response_markdown and card.response_markdown.strip():
                lines.append(card.response_markdown.strip())
            else:
                lines.extend(
                    [
                        f"- Summary: {card.summary}",
                        f"- Recommendation: {card.recommendation}",
                    ]
                )
                if card.evidence:
                    lines.append("- Evidence:")
                    lines.extend(f"  - {item}" for item in card.evidence)
                if card.risks:
                    lines.append("- Risks:")
                    lines.extend(f"  - {item}" for item in card.risks)
            lines.append("")
        self._append_named_item_section(
            lines,
            title="Documentation Check",
            items=tuple(
                f"{item.item}: {item.status.value}" for item in gate_b_checklist.documentation_check
            ),
        )
        self._append_consequence_section(
            lines,
            actions=(
                (
                    "approve",
                    (
                        "Freeze this architecture as the approved execution boundary.",
                        (
                            "Compile the approved Goal Brief and only then start "
                            "planning and execution."
                        ),
                    ),
                ),
                (
                    "revise",
                    (
                        "Keep the mission at Gate B.",
                        (
                            "Regenerate the architecture package from the approved "
                            "product document and human comments."
                        ),
                    ),
                ),
                (
                    "reject",
                    (
                        "Stop this architecture from entering planning.",
                        (
                            "Return to product alignment only if the approved product "
                            "document is no longer sufficient."
                        ),
                    ),
                ),
            ),
        )
        return "\n".join(lines).strip()

    def _render_gate_c_markdown(
        self,
        *,
        mission_id: str,
        review_package: GateCReviewPackage,
        current_gate: GateName | None,
    ) -> str:
        lines = [f"# Gate C Review - {mission_id}", ""]
        lines.extend(self._render_goal_brief_section(review_package.goal_brief))
        self._append_bullet_section(
            lines,
            title="Current Conclusion",
            items=(
                f"Governance proposals: {len(review_package.proposals)}",
                f"Decision log entries: {len(review_package.decision_log)}",
                f"Failure records: {len(review_package.failure_registry)}",
                f"Acceptance ready: {'yes' if review_package.acceptance.accepted else 'no'}",
                (
                    "Upward review: "
                    f"{review_package.upward_review_chain.overall_status.value}"
                    if review_package.upward_review_chain is not None
                    else "Upward review: unavailable"
                ),
                f"Gate C open: {'yes' if current_gate == GateName.GATE_C else 'no'}",
            ),
        )
        if current_gate == GateName.GATE_C:
            governance_reason = (
                "Governance is open because unresolved execution risks "
                "still need a human rule decision."
            )
        elif review_package.failure_registry or review_package.proposals:
            governance_reason = (
                "Provisional governance failures are already visible, "
                "but Gate C has not been opened yet."
            )
        else:
            governance_reason = "No unresolved governance items are waiting right now."
        self._append_bullet_section(
            lines,
            title="Why",
            items=(
                (
                    "Acceptance notes: " + " | ".join(review_package.acceptance.notes)
                    if review_package.acceptance.notes
                    else "Acceptance notes: none"
                ),
                governance_reason,
            ),
        )
        risks = [record.summary for record in review_package.failure_registry]
        risks.extend(
            f"{proposal.title}: {proposal.recommendation}"
            for proposal in review_package.proposals
            if proposal.status == "pending"
        )
        if not risks:
            risks.append("No unresolved governance risks were recorded.")
        self._append_bullet_section(
            lines,
            title="Main Risks",
            items=tuple(risks),
        )
        if review_package.upward_review_chain is not None:
            lines.extend(["", "## Upward Review Chain"])
            lines.append(f"- Overall: {review_package.upward_review_chain.overall_status.value}")
            lines.append(f"  - {review_package.upward_review_chain.overall_summary}")
            for layer in review_package.upward_review_chain.layers:
                lines.append(
                    f"- {layer.layer_id} {layer.role} "
                    f"[{layer.review_kind.value}] -> {layer.status.value}"
                )
                lines.append(f"  - {layer.summary}")
                if layer.evidence:
                    lines.append("  - evidence:")
                    for item in layer.evidence:
                        lines.append(f"    - {item}")
                if layer.guidance:
                    lines.append("  - guidance:")
                    for item in layer.guidance:
                        lines.append(f"    - {item}")
        lines.extend(["", "## Evidence"])
        self._append_named_item_section(
            lines,
            title="Decision Log",
            items=tuple(
                (
                    f"{entry.summary} | artifacts: "
                    f"{', '.join(entry.artifact_refs) if entry.artifact_refs else 'none'}"
                )
                for entry in review_package.decision_log
            ),
        )
        self._append_named_item_section(
            lines,
            title="Failure Registry",
            items=tuple(
                (
                    f"{failure.source}: {failure.summary}"
                    + (
                        f" | retry_directive: {failure.retry_directive}"
                        if failure.retry_directive is not None
                        else ""
                    )
                    + (
                        f" | artifacts: {', '.join(failure.artifact_refs)}"
                        if failure.artifact_refs
                        else ""
                    )
                )
                for failure in review_package.failure_registry
            ),
        )
        self._append_named_item_section(
            lines,
            title="Proposals",
            items=tuple(
                (
                    f"{proposal.proposal_id} [{proposal.status.value}] "
                    f"{proposal.title} | {proposal.recommendation}"
                )
                for proposal in review_package.proposals
            ),
        )
        self._append_consequence_section(
            lines,
            actions=(
                (
                    "approve",
                    (
                        "Approve the current proposal and keep governance open "
                        "until all pending proposals resolve.",
                        "When the last proposal is resolved, close the governance gate.",
                    ),
                ),
                (
                    "revise",
                    (
                        "Not supported at Gate C.",
                        "Go back to execution or generate fresh evidence "
                        "before creating a new proposal.",
                    ),
                ),
                (
                    "reject",
                    (
                        "Reject the proposal and preserve the governance loop "
                        "for the remaining pending items.",
                        "Use this when the rule change is not justified by the evidence.",
                    ),
                ),
            ),
        )
        return "\n".join(lines).strip()

    def _build_gate_review_package(
        self,
        mission_id: str,
        gate: GateName,
    ) -> GateAReviewPackage | GateBReviewPackage | GateCReviewPackage:
        if gate == GateName.GATE_A:
            return GateAReviewPackage(
                strategic_intent=self.get_strategic_intent(mission_id),
                strategic_cards=self.get_strategic_cards(mission_id),
                product_document=self.get_product_document(mission_id),
                goal_brief=self.get_goal_brief(mission_id),
                brief=self.get_brief(mission_id),
                option_memo=self.get_option_memo(mission_id),
                cards=self.get_cards(mission_id),
            )
        if gate == GateName.GATE_B:
            product_document = self.get_product_document(mission_id)
            architecture_document = self.get_architecture_document(mission_id)
            brief = self.get_brief(mission_id)
            option_memo = self.get_option_memo(mission_id)
            cards = self.get_architecture_cards(mission_id)
            goal_brief_preview = self._build_goal_brief_from_approved_docs(
                brief=brief,
                product_document=product_document,
                architecture_document=architecture_document,
            )
            gate_b_checklist = self._build_gate_b_checklist(
                mission_id=mission_id,
                product_document=product_document,
                architecture_document=architecture_document,
                brief=brief,
                option_memo=option_memo,
                goal_brief_preview=goal_brief_preview,
                cards=cards,
            )
            return GateBReviewPackage(
                product_document=product_document,
                oss_leverage_memo=self.get_oss_leverage_memo(mission_id),
                architecture_document=architecture_document,
                brief=brief,
                option_memo=option_memo,
                goal_brief_preview=goal_brief_preview,
                cards=cards,
                gate_b_checklist=gate_b_checklist,
            )
        governance = self.get_governance(mission_id)
        return GateCReviewPackage(
            goal_brief=self.get_goal_brief(mission_id),
            brief=self.get_brief(mission_id),
            acceptance=self.get_acceptance(mission_id),
            governance=governance,
            upward_review_chain=self.get_upward_review_chain(mission_id),
            decision_log=governance.decisions,
            failure_registry=governance.failures,
            proposals=governance.proposals,
        )

    def _build_gate_b_checklist(
        self,
        *,
        mission_id: str,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        brief: MissionBrief,
        option_memo: OptionMemo,
        goal_brief_preview: GoalBrief,
        cards: tuple[ArchitectureViewpointCard, ...],
    ) -> GateBChecklist:
        return GateBChecklist(
            goal_alignment=self._build_gate_b_goal_alignment_items(
                mission_id=mission_id,
                product_document=product_document,
                architecture_document=architecture_document,
                goal_brief_preview=goal_brief_preview,
                option_memo=option_memo,
            ),
            requirement_coverage=self._build_gate_b_requirement_coverage_items(
                product_document=product_document,
                architecture_document=architecture_document,
                option_memo=option_memo,
                brief=brief,
            ),
            risk_assessment=self._build_gate_b_risk_assessment_items(
                product_document=product_document,
                architecture_document=architecture_document,
                cards=cards,
            ),
            documentation_check=self._build_gate_b_documentation_check_items(
                architecture_document=architecture_document,
                cards=cards,
            ),
        )

    def _gate_b_scope_modules(
        self,
        *,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        option_memo: OptionMemo,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        approved_product_modules = tuple(
            dict.fromkeys(
                module.strip()
                for module in (
                    architecture_document.approved_product_modules
                    or product_document.recommended_modules
                    or option_memo.modules
                )
                if module.strip()
            )
        )
        execution_modules = tuple(
            dict.fromkeys(
                module.strip()
                for module in architecture_document.recommended_modules
                if module.strip()
            )
        )
        responsibility_modules = tuple(
            dict.fromkeys(
                module.module.strip()
                for module in architecture_document.module_responsibilities
                if module.module.strip()
            )
        )
        return approved_product_modules, execution_modules, responsibility_modules

    def _evaluate_gate_b_readiness(
        self,
        gate_b_checklist: GateBChecklist,
    ) -> tuple[bool, tuple[str, ...]]:
        blockers = [
            f"goal alignment: {item.claim}"
            for item in gate_b_checklist.goal_alignment
            if item.status != CoverageStatus.COVERED
        ]
        blockers.extend(
            f"requirement coverage: {item.criterion}"
            for item in gate_b_checklist.requirement_coverage
            if item.status != CoverageStatus.COVERED
        )
        blockers.extend(
            f"documentation: {item.item}"
            for item in gate_b_checklist.documentation_check
            if item.status != DocumentationStatus.PASS
        )
        normalized_blockers = tuple(dict.fromkeys(blockers))
        return not normalized_blockers, normalized_blockers

    def _build_gate_b_goal_alignment_items(
        self,
        *,
        mission_id: str,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        goal_brief_preview: GoalBrief,
        option_memo: OptionMemo,
    ) -> tuple[GoalAlignmentItem, ...]:
        product_modules = set(product_document.recommended_modules or option_memo.modules)
        approved_product_modules, execution_modules, responsibility_modules = (
            self._gate_b_scope_modules(
                product_document=product_document,
                architecture_document=architecture_document,
                option_memo=option_memo,
            )
        )
        architecture_scope_modules = set(approved_product_modules)
        execution_scope_modules = set(execution_modules or responsibility_modules)
        scope_mismatch = tuple(
            sorted(product_modules.symmetric_difference(architecture_scope_modules))
        )
        unmapped_execution_modules = tuple(
            sorted(execution_scope_modules - architecture_scope_modules)
        )
        module_status = (
            CoverageStatus.COVERED
            if not scope_mismatch and not unmapped_execution_modules
            else CoverageStatus.PARTIAL
        )
        module_evidence = (
            "product-approved modules: "
            + (", ".join(sorted(product_modules)) if product_modules else "none"),
            "architecture scope anchors: "
            + (", ".join(approved_product_modules) if approved_product_modules else "none"),
            "execution modules: "
            + (
                ", ".join(execution_modules or responsibility_modules)
                if execution_modules or responsibility_modules
                else "none"
            ),
        )
        if scope_mismatch:
            module_evidence += (
                "scope anchor mismatch detected: " + ", ".join(scope_mismatch),
            )
        if unmapped_execution_modules:
            module_evidence += (
                "execution modules without explicit product mapping: "
                + ", ".join(unmapped_execution_modules),
            )

        goal_status = (
            CoverageStatus.COVERED
            if architecture_document.goal == product_document.goal == goal_brief_preview.goal
            else CoverageStatus.PARTIAL
        )
        brief_ref = f"mission_brief:{mission_id}"
        preview_evidence = (
            f"goal brief preview goal: {goal_brief_preview.goal}",
            f"product goal: {product_document.goal}",
            f"architecture goal: {architecture_document.goal}",
            f"execution will compile from {brief_ref} only after Gate B approval",
        )
        return (
            GoalAlignmentItem(
                claim=(
                    "architecture preserves the approved product module set and makes "
                    "execution decomposition explicit"
                ),
                evidence=module_evidence,
                status=module_status,
            ),
            GoalAlignmentItem(
                claim="product goal, architecture goal, and Gate B goal brief preview are aligned",
                evidence=preview_evidence,
                status=goal_status,
            ),
        )

    def _build_gate_b_requirement_coverage_items(
        self,
        *,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        option_memo: OptionMemo,
        brief: MissionBrief,
    ) -> tuple[RequirementCoverageItem, ...]:
        approved_product_modules, execution_modules, responsibility_modules = (
            self._gate_b_scope_modules(
                product_document=product_document,
                architecture_document=architecture_document,
                option_memo=option_memo,
            )
        )
        product_modules = tuple(product_document.recommended_modules)
        approved_scope_status = (
            CoverageStatus.COVERED
            if set(product_modules).issubset(set(approved_product_modules))
            else CoverageStatus.PARTIAL
        )
        execution_trace_status = (
            CoverageStatus.COVERED
            if responsibility_modules
            and set(responsibility_modules).issubset(set(approved_product_modules))
            and set(execution_modules or responsibility_modules).issubset(
                set(approved_product_modules)
            )
            else CoverageStatus.PARTIAL
        )
        items: list[RequirementCoverageItem] = [
            RequirementCoverageItem(
                criterion="approved product modules remain preserved in the architecture package",
                evidence=(
                    f"product modules: {', '.join(product_modules) or 'none'}",
                    "architecture scope anchors: "
                    + (", ".join(approved_product_modules) or "none"),
                ),
                status=approved_scope_status,
            ),
            RequirementCoverageItem(
                criterion=(
                    "execution module responsibilities are explicitly traceable to approved "
                    "product modules"
                ),
                evidence=(
                    "approved product modules: "
                    + (", ".join(approved_product_modules) or "none"),
                    "execution modules: "
                    + (", ".join(execution_modules) or "none"),
                    "module responsibilities: "
                    + (", ".join(responsibility_modules) or "none"),
                ),
                status=execution_trace_status,
            ),
            RequirementCoverageItem(
                criterion="architecture defines data flow, interface contracts, and boundary rules",
                evidence=(
                    f"data_flow={len(architecture_document.data_flow)}",
                    f"interface_contracts={len(architecture_document.interface_contracts)}",
                    f"boundary_rules={len(architecture_document.boundary_rules)}",
                ),
                status=(
                    CoverageStatus.COVERED
                    if architecture_document.data_flow
                    and architecture_document.interface_contracts
                    and architecture_document.boundary_rules
                    else CoverageStatus.PARTIAL
                ),
            ),
        ]
        for criterion in brief.acceptance_criteria:
            lowered = criterion.lower()
            evidence: list[str] = []
            if "module" in lowered or "boundary" in lowered:
                evidence.append(
                    "module responsibilities declared: "
                    f"{len(architecture_document.module_responsibilities)}"
                )
            if "interface" in lowered or "contract" in lowered or "api" in lowered:
                evidence.append(
                    "interface contracts declared: "
                    f"{len(architecture_document.interface_contracts)}"
                )
            if "task" in lowered or "decomposition" in lowered or "plan" in lowered:
                evidence.append(
                    "task decomposition rules: "
                    f"{len(architecture_document.task_decomposition_rules)}"
                )
            if not evidence:
                evidence.append(
                    "architecture review keeps this criterion visible for later planning"
                )
            items.append(
                RequirementCoverageItem(
                    criterion=criterion,
                    evidence=tuple(evidence),
                    status=CoverageStatus.COVERED,
                )
            )
        return tuple(items)

    def _build_gate_b_risk_assessment_items(
        self,
        *,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        cards: tuple[ArchitectureViewpointCard, ...],
    ) -> tuple[RiskAssessmentItem, ...]:
        items = [
            RiskAssessmentItem(
                risk=risk,
                source="product_document.key_risks",
                severity=RiskSeverity.MEDIUM,
            )
            for risk in product_document.key_risks
        ]
        items.extend(
            RiskAssessmentItem(
                risk=constraint,
                source="architecture_document.implementation_constraints",
                severity=RiskSeverity.HIGH,
            )
            for constraint in architecture_document.implementation_constraints
        )
        items.extend(
            RiskAssessmentItem(
                risk=risk,
                source="architecture_document.review_risks",
                severity=RiskSeverity.MEDIUM,
            )
            for risk in architecture_document.review_risks
        )
        items.extend(
            RiskAssessmentItem(
                risk=risk,
                source=f"architecture_card:{card.role.value}",
                severity=RiskSeverity.MEDIUM,
            )
            for card in cards
            for risk in card.risks
            if risk not in architecture_document.review_risks
        )
        if not items:
            return (
                RiskAssessmentItem(
                    risk="no explicit architecture risks were recorded",
                    source="gate_b_review",
                    severity=RiskSeverity.LOW,
                ),
            )
        return tuple(items)

    def _build_gate_b_documentation_check_items(
        self,
        *,
        architecture_document: ArchitectureDocument,
        cards: tuple[ArchitectureViewpointCard, ...],
    ) -> tuple[DocumentationChecklistItem, ...]:
        return (
            DocumentationChecklistItem(
                item="architecture document declares module responsibilities",
                status=(
                    DocumentationStatus.PASS
                    if architecture_document.module_responsibilities
                    else DocumentationStatus.FAIL
                ),
            ),
            DocumentationChecklistItem(
                item="architecture document declares interface contracts",
                status=(
                    DocumentationStatus.PASS
                    if architecture_document.interface_contracts
                    else DocumentationStatus.FAIL
                ),
            ),
            DocumentationChecklistItem(
                item="architecture document declares boundary rules",
                status=(
                    DocumentationStatus.PASS
                    if architecture_document.boundary_rules
                    else DocumentationStatus.FAIL
                ),
            ),
            DocumentationChecklistItem(
                item="architecture review includes role evidence cards",
                status=(
                    DocumentationStatus.PASS
                    if cards
                    else DocumentationStatus.FAIL
                ),
            ),
        )

    def _build_goal_alignment_items(
        self,
        *,
        mission_id: str,
        goal_brief: GoalBrief,
        option_memo: OptionMemo,
        task_contracts: tuple[TaskContract, ...],
        execution_reports: tuple[ExecutionReport, ...],
        qa_reports: tuple[QAReport, ...],
        repository_report: RepositoryQAReport | None,
        acceptance: AcceptanceSummary,
    ) -> tuple[GoalAlignmentItem, ...]:
        items: list[GoalAlignmentItem] = []
        module_evidence: tuple[str, ...]
        planned_modules = set(option_memo.modules)
        contract_modules = {contract.module for contract in task_contracts}
        if not task_contracts:
            module_status = CoverageStatus.PARTIAL if planned_modules else CoverageStatus.UNCOVERED
            module_evidence = (
                ("option memo defines approved modules",)
                if planned_modules
                else ("no task contracts or approved modules are available yet",)
            )
        else:
            off_plan_modules = sorted(contract_modules - planned_modules)
            if off_plan_modules:
                module_status = CoverageStatus.PARTIAL
                approved_modules = ", ".join(option_memo.modules) if option_memo.modules else "none"
                module_evidence = (
                    f"off-plan contract modules detected: {', '.join(off_plan_modules)}",
                    f"approved modules: {approved_modules}",
                )
            else:
                module_status = CoverageStatus.COVERED
                module_evidence = (
                    "task contract modules stay within approved modules: "
                    + ", ".join(sorted(contract_modules)),
                )
        items.append(
            GoalAlignmentItem(
                claim="execution scope remains inside the modules approved at Gate A",
                evidence=module_evidence,
                status=module_status,
            )
        )

        brief_ref = f"mission_brief:{mission_id}"
        missing_traceability = [
            contract.task_id
            for contract in task_contracts
            if contract.traceability.mission_brief_ref != brief_ref
        ]
        missing_acceptance_links = [
            contract.task_id
            for contract in task_contracts
            if goal_brief.acceptance_criteria
            and not contract.traceability.acceptance_criteria_refs
        ]
        trace_evidence: tuple[str, ...]
        if not task_contracts:
            trace_status = CoverageStatus.UNCOVERED
            trace_evidence = ("no task contracts exist to trace back to the goal brief",)
        elif missing_traceability or missing_acceptance_links:
            trace_status = CoverageStatus.PARTIAL
            trace_evidence_list: list[str] = []
            if missing_traceability:
                trace_evidence_list.append(
                    "missing mission brief refs: " + ", ".join(missing_traceability)
                )
            if missing_acceptance_links:
                trace_evidence_list.append(
                    "missing acceptance refs: " + ", ".join(missing_acceptance_links)
                )
            trace_evidence = tuple(trace_evidence_list)
        else:
            trace_status = CoverageStatus.COVERED
            trace_evidence = (
                f"all {len(task_contracts)} task contracts trace back to {brief_ref}",
            )
        items.append(
            GoalAlignmentItem(
                claim="every task contract can explain which approved goal brief it serves",
                evidence=trace_evidence,
                status=trace_status,
            )
        )

        qa_pass_count = sum(report.status == QAStatus.PASS for report in qa_reports)
        execution_success_count = sum(
            report.status == ExecutionStatus.SUCCEEDED for report in execution_reports
        )
        evidence_lines = [
            f"execution reports succeeded: {execution_success_count}/{len(execution_reports)}",
            f"qa reports passed: {qa_pass_count}/{len(qa_reports)}",
        ]
        if repository_report is not None:
            evidence_lines.append(f"repository qa status: {repository_report.status.value}")
        if acceptance.notes:
            evidence_lines.append("acceptance notes: " + " | ".join(acceptance.notes))
        if acceptance.accepted:
            delivery_status = CoverageStatus.COVERED
        elif execution_reports or qa_reports or repository_report is not None:
            delivery_status = CoverageStatus.PARTIAL
        else:
            delivery_status = CoverageStatus.UNCOVERED
        items.append(
            GoalAlignmentItem(
                claim="final delivery evidence is reviewed against the approved goal brief",
                evidence=tuple(evidence_lines),
                status=delivery_status,
            )
        )
        return tuple(items)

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
        required_docs.update({"README.md", "TODO.md"})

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
        *,
        review_package: GateAReviewPackage | GateBReviewPackage | GateCReviewPackage | None = None,
    ) -> str:
        if gate == GateName.GATE_A:
            if mission.current_gate == GateName.GATE_A:
                return "mission brief and option memo are ready for direction approval"
            return "Gate A packages the brief, viewpoint cards, and option memo for review"
        if gate == GateName.GATE_B:
            ready_for_approval = False
            blockers: tuple[str, ...] = ()
            if isinstance(review_package, GateBReviewPackage):
                ready_for_approval, blockers = self._evaluate_gate_b_readiness(
                    review_package.gate_b_checklist
                )
            if mission.current_gate == GateName.GATE_B:
                if not ready_for_approval:
                    return (
                        "architecture review is waiting on unresolved Gate B checklist items: "
                        + ", ".join(blockers[:2])
                    )
                return (
                    "architecture document, architecture role evidence, and "
                    "goal-brief preview are ready for architecture approval"
                )
            return "Gate B packages approved-product-to-architecture evidence for review"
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
