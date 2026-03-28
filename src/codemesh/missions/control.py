from __future__ import annotations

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
    StubExecutor,
    WorkspaceLifecycleStatus,
    read_task_workspace_record,
)
from codemesh.gates import (
    GateAction,
    GateAReviewPackage,
    GateBReviewPackage,
    GateCReviewPackage,
    GateDecision,
    GateName,
    GatePacket,
    GateService,
)
from codemesh.governance import GovernanceProposal, GovernanceService, GovernanceSummary
from codemesh.missions.events import MissionEvent, MissionEventStore, MissionEventSubscription
from codemesh.missions.models import Mission, MissionArtifactRefs, MissionRecord
from codemesh.missions.orchestrator import MissionOrchestrator
from codemesh.missions.persistence import MissionStateRepository, PersistedMissionState
from codemesh.missions.service import MissionService
from codemesh.missions.workflow import MissionWorkflowService
from codemesh.observability import (
    ObservabilityStore,
    OperationMetricsSummary,
    OperationRecord,
    OperationStatus,
    TraceMetricsSummary,
    TraceTreeSummary,
)
from codemesh.planning import PlanningService, TaskContract, TaskTree
from codemesh.qa import QAService
from codemesh.qa.models import (
    AcceptanceSummary,
    BranchAcceptanceReport,
    QAReport,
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
        self._restore_persisted_state()

    def create_and_run(
        self,
        raw_request: str,
        *,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        executor: CodexExecutor | None = None,
    ) -> MissionRecord:
        record = self.create_mission(raw_request, module=module, modules=modules)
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
    ) -> MissionRecord:
        normalized_request = requirement.strip()
        if not normalized_request:
            raise MissionControlError("raw_request must not be empty")

        mission = self._mission_service.create_mission(normalized_request)
        mission = self._mission_service.start_deciding(mission)
        bundle = self._decision_service.build_bundle(normalized_request)
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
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

    def get_task_workspace(self, mission_id: str, task_id: str) -> dict[str, object]:
        self.get_mission(mission_id)
        if self._workspace_root is None:
            raise MissionArtifactError("workspace protocol is not enabled for this runtime")
        workspace_path = (self._workspace_root / mission_id / task_id).resolve()
        if not workspace_path.exists() or not workspace_path.is_dir():
            metadata = read_task_workspace_record(workspace_path)
            if metadata and metadata.get("workspace_exists") is False:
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
        if isinstance(raw_metadata.get("retry_safe"), bool):
            payload["retry_safe"] = raw_metadata["retry_safe"]
        if isinstance(raw_metadata.get("cleanup_safe"), bool):
            payload["cleanup_safe"] = raw_metadata["cleanup_safe"]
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
        finalized_reason = self._coerce_optional_str(metadata.get("finalized_reason"))
        if lifecycle_status == WorkspaceLifecycleStatus.ACTIVE.value:
            return "workspace is active and can be opened directly"
        if lifecycle_status == WorkspaceLifecycleStatus.RETAINED.value:
            return (
                "workspace was retained after execution failure or block; "
                "inspect and retry from this preserved context"
            )
        if lifecycle_status == WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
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
            try:
                task_tree = self.get_task_tree(mission_id)
                execution_reports = self.get_execution_reports(mission_id)
                qa_reports = self.get_qa_reports(mission_id)
                branch_reports = self.get_branch_acceptance_reports(mission_id)
                repository_report = self.get_repository_qa_report(mission_id)
            except MissionArtifactError:
                task_tree = None
                execution_reports = ()
                qa_reports = ()
                branch_reports = ()
                repository_report = None
            return GateBReviewPackage(
                brief=self.get_brief(mission_id),
                option_memo=self.get_option_memo(mission_id),
                task_tree=task_tree,
                execution_reports=execution_reports,
                qa_reports=qa_reports,
                branch_acceptance_reports=branch_reports,
                repository_qa_report=repository_report,
                acceptance=self.get_acceptance(mission_id),
            )
        governance = self.get_governance(mission_id)
        return GateCReviewPackage(
            governance=governance,
            decision_log=governance.decisions,
            failure_registry=governance.failures,
            proposals=governance.proposals,
        )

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
