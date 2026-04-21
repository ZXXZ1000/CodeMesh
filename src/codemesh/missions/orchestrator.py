from __future__ import annotations

from codemesh.artifacts import ArtifactEnvelope, ArtifactStore
from codemesh.decision import DecisionBundle, DecisionService, GoalBrief
from codemesh.execution import CodexExecutor, ExecutionReport, UnavailableExecutor
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.governance import GovernanceService, GovernanceSummary
from codemesh.missions.models import Mission, MissionSnapshot
from codemesh.missions.service import MissionService
from codemesh.missions.workflow import MissionWorkflowService, MissionWorkflowSummary
from codemesh.planning import ArchitectureDocument, PlanningService, ProductExecutionMapping
from codemesh.qa import QAReport
from codemesh.shared import StrictModel


class MissionOrchestrationError(RuntimeError):
    pass


class MissionRunResult(StrictModel):
    mission_snapshot: MissionSnapshot
    decision_bundle: DecisionBundle
    workflow_summary: MissionWorkflowSummary
    execution_report: ExecutionReport
    qa_report: QAReport
    governance_summary: GovernanceSummary


class MissionOrchestrator:
    def __init__(
        self,
        *,
        artifact_store: ArtifactStore,
        mission_service: MissionService,
        decision_service: DecisionService,
        planning_service: PlanningService,
        governance_service: GovernanceService,
        workflow_service: MissionWorkflowService,
    ) -> None:
        self._artifact_store = artifact_store
        self._mission_service = mission_service
        self._decision_service = decision_service
        self._planning_service = planning_service
        self._governance_service = governance_service
        self._workflow_service = workflow_service

    def run_minimal_flow(
        self,
        raw_request: str,
        *,
        module: str | None = None,
        executor: CodexExecutor | None = None,
    ) -> MissionRunResult:
        mission = self._mission_service.create_mission(raw_request)
        mission = self._mission_service.start_deciding(mission)

        decision_bundle = self._decision_service.build_bundle(raw_request)
        mission = self._store_artifact(mission, "mission_brief", decision_bundle.mission_brief)
        mission = self._store_viewpoint_cards(mission, decision_bundle)
        mission = self._store_artifact(
            mission,
            "product_document",
            decision_bundle.product_document,
        )
        mission = self._store_artifact(mission, "option_memo", decision_bundle.option_memo)

        mission = self._mission_service.open_gate(mission, GateName.GATE_A)
        mission = self._mission_service.apply_gate_decision(
            mission,
            GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
        )
        planned_modules = (module,) if module is not None else decision_bundle.option_memo.modules
        architecture_document = self._planning_service.build_architecture_document(
            product_document=decision_bundle.product_document,
            mission_brief=decision_bundle.mission_brief,
            option_memo=decision_bundle.option_memo,
            modules=planned_modules,
            product_document_ref=f"product_document:{mission.mission_id}",
        )
        architecture_document_id = f"architecture_document:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            architecture_document_id,
            architecture_document,
        )
        product_execution_mapping = self._planning_service.build_product_execution_mapping(
            architecture_document=architecture_document,
            architecture_document_ref=architecture_document_id,
        )
        product_execution_mapping_id = f"product_execution_mapping:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            product_execution_mapping_id,
            product_execution_mapping,
        )
        goal_brief = self._build_goal_brief(
            decision_bundle=decision_bundle,
            architecture_document=architecture_document,
            product_execution_mapping=product_execution_mapping,
            product_execution_mapping_ref=product_execution_mapping_id,
        )
        goal_brief_id = f"goal_brief:{mission.mission_id}"
        mission = self._store_artifact_with_id(mission, goal_brief_id, goal_brief)
        mission = self._mission_service.open_gate(mission, GateName.GATE_B)
        mission = self._mission_service.apply_gate_decision(
            mission,
            GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        )

        planned = self._workflow_service.plan_foundation(
            mission,
            modules=planned_modules,
            goal=goal_brief.goal,
            acceptance_criteria=goal_brief.acceptance_criteria,
            product_document_ref=f"product_document:{mission.mission_id}",
            goal_brief_ref=goal_brief_id,
            architecture_document=architecture_document,
            architecture_document_ref=architecture_document_id,
            product_execution_mapping_ref=product_execution_mapping_id,
        )
        workflow_summary = self._workflow_service.execute_foundation(
            planned.mission,
            contracts=planned.contracts,
            executor=executor
            or UnavailableExecutor(
                reason=(
                    "no real executor configured for minimal flow; pass executor "
                    "or executor_command explicitly"
                )
            ),
        )
        if not workflow_summary.ready_for_gate_b:
            raise MissionOrchestrationError(
                "minimal flow did not produce a governance-ready execution set"
            )

        execution_report = self._read_execution_report(workflow_summary.execution_report_ids[0])
        qa_report = self._read_qa_report(workflow_summary.qa_report_ids[0])
        mission = workflow_summary.mission

        decision_entry = self._governance_service.record_decision(
            mission_id=mission.mission_id,
            summary="minimal mission flow completed",
            artifact_refs=(
                f"mission_brief:{mission.mission_id}",
                f"viewpoint_cards:{mission.mission_id}",
                f"product_document:{mission.mission_id}",
                architecture_document_id,
                product_execution_mapping_id,
                goal_brief_id,
                f"option_memo:{mission.mission_id}",
                *planned.task_contract_ids,
                *workflow_summary.execution_report_ids,
                *workflow_summary.qa_report_ids,
            ),
        )
        governance_summary = self._governance_service.summarize(
            decisions=(decision_entry,),
            failures=(),
        )
        mission = self._mission_service.close_governance(mission)

        return MissionRunResult(
            mission_snapshot=self._mission_service.snapshot(mission),
            decision_bundle=decision_bundle,
            workflow_summary=workflow_summary,
            execution_report=execution_report,
            qa_report=qa_report,
            governance_summary=governance_summary,
        )

    def _store_artifact_with_id(
        self,
        mission: Mission,
        artifact_id: str,
        model: StrictModel,
    ) -> Mission:
        envelope = ArtifactEnvelope.from_model(
            artifact_id,
            model,
            produced_by="orchestrator",
        )
        self._artifact_store.put(envelope)
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _build_goal_brief(
        self,
        *,
        decision_bundle: DecisionBundle,
        architecture_document: ArchitectureDocument,
        product_execution_mapping: ProductExecutionMapping,
        product_execution_mapping_ref: str | None = None,
    ) -> GoalBrief:
        brief = decision_bundle.mission_brief
        product_document = decision_bundle.product_document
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
                        f"execution module: {module}"
                        for module in product_execution_mapping.execution_modules
                    ),
                )
            )
        )
        module_traceability = tuple(
            f"{entry.execution_module} -> "
            f"{', '.join(entry.product_scope_refs) if entry.product_scope_refs else 'none'} "
            f"({entry.status.value})"
            for entry in product_execution_mapping.entries
        )
        return GoalBrief(
            goal=product_document.goal,
            in_scope=in_scope,
            out_of_scope=product_document.out_of_scope,
            acceptance_criteria=product_document.acceptance_criteria,
            risk_boundaries=risk_boundaries,
            approved_product_modules=product_execution_mapping.approved_product_modules,
            execution_modules=product_execution_mapping.execution_modules,
            module_traceability=module_traceability,
            product_execution_mapping_ref=product_execution_mapping_ref,
            coding_profile=brief.coding_profile,
        )

    def _store_artifact(self, mission: Mission, prefix: str, model: StrictModel) -> Mission:
        artifact_id = f"{prefix}:{mission.mission_id}"
        envelope = ArtifactEnvelope.from_model(
            artifact_id,
            model,
            produced_by="orchestrator",
        )
        self._artifact_store.put(envelope)
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _store_viewpoint_cards(self, mission: Mission, bundle: DecisionBundle) -> Mission:
        artifact_id = f"viewpoint_cards:{mission.mission_id}"
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type="generic",
                produced_by="orchestrator",
                content={"cards": [card.model_dump(mode="python") for card in bundle.cards]},
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _read_execution_report(self, artifact_id: str) -> ExecutionReport:
        content = self._artifact_store.get(artifact_id).artifact.content
        return ExecutionReport.model_validate(content)

    def _read_qa_report(self, artifact_id: str) -> QAReport:
        return QAReport.model_validate(self._artifact_store.get(artifact_id).artifact.content)
