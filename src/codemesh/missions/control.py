from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from codemesh.architecture import (
    ArchitectureApprovalVerdict,
    ArchitectureRole,
    ArchitectureService,
    ArchitectureViewpointCard,
    OssLeverageMemo,
)
from codemesh.artifacts import (
    ArtifactEnvelope,
    ArtifactNotFoundError,
    ArtifactRecord,
    ArtifactStore,
)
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
    ProductExecutionMapping,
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
_INTERNAL_PRODUCT_SCOPE_MODULES = frozenset(
    {
        "architecture",
        "artifacts",
        "decision",
        "execution",
        "gates",
        "governance",
        "llm",
        "organization",
        "planning",
        "qa",
    }
)
_PRODUCT_SCOPE_EXPLICIT_ALIASES: dict[str, tuple[str, ...]] = {
    "api": ("api", "apis", "http", "endpoint", "endpoints"),
    "app": ("app", "apps", "runtime"),
    "architecture": ("architecture", "boundary", "boundaries", "interface", "interfaces"),
    "artifacts": ("artifact", "artifacts", "schema", "schemas"),
    "decision": ("decision", "decisions", "brief", "memo", "prompt", "prompts"),
    "execution": ("execution", "executor", "executors", "workspace", "workspaces", "patch"),
    "gates": ("gate", "gates", "gate_a", "gate_b", "gate_c"),
    "governance": ("governance", "policy", "policies", "rule", "rules"),
    "llm": ("llm", "model", "models", "provider", "providers"),
    "missions": ("mission", "missions", "workflow", "workflows", "orchestrator"),
    "observability": (
        "observability",
        "signal",
        "signals",
        "event",
        "events",
        "observe",
        "observation",
        "trace",
        "traces",
        "telemetry",
    ),
    "organization": ("organization", "role", "roles", "blueprint"),
    "planning": ("plan", "plans", "planning", "task", "tasks", "contract", "contracts"),
    "presentation": ("presentation", "presenter", "view", "views", "screen", "screens", "ui"),
    "qa": ("qa", "test", "tests", "testing", "coverage", "pytest"),
    "shell": ("shell", "cli", "command", "commands", "terminal"),
    "tui": ("tui",),
}
_MODULE_GROUNDING_ALIASES: dict[str, tuple[str, ...]] = {
    "api": ("api",),
    "http": ("api",),
    "service": ("api",),
    "app": ("app",),
    "runtime": ("app",),
    "mission": ("missions",),
    "missions": ("missions",),
    "workflow": ("missions",),
    "orchestrator": ("missions",),
    "decision": ("decision",),
    "brief": ("decision",),
    "memo": ("decision",),
    "prompt": ("decision",),
    "context": ("decision",),
    "architecture": ("architecture",),
    "boundary": ("architecture",),
    "interface": ("architecture",),
    "reliability": ("architecture",),
    "security": ("architecture",),
    "task": ("planning",),
    "tasks": ("planning",),
    "plan": ("planning",),
    "planning": ("planning",),
    "contract": ("planning",),
    "contracts": ("planning",),
    "execute": ("execution",),
    "execution": ("execution",),
    "executor": ("execution",),
    "codex": ("execution",),
    "workspace": ("execution",),
    "patch": ("execution",),
    "merge": ("execution",),
    "qa": ("qa",),
    "test": ("qa",),
    "tests": ("qa",),
    "pytest": ("qa",),
    "coverage": ("qa",),
    "governance": ("governance",),
    "policy": ("governance",),
    "rule": ("governance",),
    "rules": ("governance",),
    "gate": ("gates",),
    "gates": ("gates",),
    "approval": ("gates", "governance"),
    "approve": ("gates", "governance"),
    "artifact": ("artifacts",),
    "artifacts": ("artifacts",),
    "schema": ("artifacts",),
    "model": ("llm",),
    "llm": ("llm",),
    "provider": ("llm",),
    "signal": ("observability",),
    "watch": ("observability",),
    "trace": ("observability",),
    "event": ("observability",),
    "events": ("observability",),
    "observe": ("observability",),
    "observation": ("observability",),
    "shell": ("shell",),
    "cli": ("shell",),
    "command": ("shell",),
    "terminal": ("shell",),
    "tui": ("tui",),
    "ui": ("presentation",),
    "view": ("presentation",),
    "screen": ("presentation",),
    "presenter": ("presentation",),
    "presentation": ("presentation",),
    "organization": ("organization",),
    "role": ("organization",),
    "blueprint": ("organization",),
}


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

    def _repo_module_inventory(self) -> tuple[str, ...]:
        source_root = self._workflow_service.codebase_root / "src" / "codemesh"
        if not source_root.exists() or not source_root.is_dir():
            return ()
        modules: list[str] = []
        for entry in sorted(source_root.iterdir(), key=lambda item: item.name):
            if not entry.is_dir() or entry.name.startswith("__"):
                continue
            if (entry / "__init__.py").is_file():
                modules.append(entry.name)
        return tuple(modules)

    def _ground_decision_bundle_modules(
        self,
        *,
        bundle: DecisionBundle,
        raw_request: str,
        requested_modules: tuple[str, ...] | None,
    ) -> DecisionBundle:
        if requested_modules:
            return bundle
        inventory = self._repo_module_inventory()
        if not inventory or not bundle.option_memo.modules:
            return bundle
        grounded_modules = self._ground_modules_to_inventory(
            bundle.option_memo.modules,
            raw_request=raw_request,
            inventory=inventory,
        )
        product_scope_anchor = " ".join(
            (
                raw_request,
                bundle.mission_brief.goal,
                *bundle.mission_brief.in_scope,
                *bundle.mission_brief.acceptance_criteria,
                *bundle.strategic_intent.revision_comments,
                *bundle.product_document.revision_comments,
                *bundle.product_document.in_scope,
                *bundle.product_document.acceptance_criteria,
            )
        )
        explicit_product_modules = self._explicit_product_scope_modules(
            anchor_text=product_scope_anchor,
            inventory=inventory,
        )
        grounded_modules, deferred_modules = self._filter_internal_product_modules(
            grounded_modules,
            explicit_product_modules=explicit_product_modules,
            anchor_text=product_scope_anchor,
            inventory=inventory,
        )
        grounding_note = (
            "Repo-grounded modules selected from the current codebase inventory: "
            + ", ".join(grounded_modules)
        )
        if deferred_modules:
            grounding_note = (
                f"{grounding_note}. Deferred non-surface or internal modules until architecture "
                f"proves explicit product traceability: {', '.join(deferred_modules)}"
            )
        constraint_note = (
            "Repo-grounded module selection: use only modules confirmed in the current "
            "codebase inventory."
        )
        if deferred_modules:
            constraint_note = (
                "Repo-grounded product scope selection: defer internal or non-surface modules "
                "until architecture proves explicit product traceability."
            )

        if grounded_modules == bundle.option_memo.modules:
            return bundle
        grounded_brief = bundle.mission_brief.model_copy(
            update={
                "constraints": tuple(
                    dict.fromkeys(
                        (*bundle.mission_brief.constraints, constraint_note)
                    )
                )
            }
        )
        grounded_memo = bundle.option_memo.model_copy(
            update={
                "modules": grounded_modules,
                "rationale": f"{bundle.option_memo.rationale} {grounding_note}".strip(),
            }
        )
        grounded_product_document = bundle.product_document.model_copy(
            update={
                "constraints": tuple(
                    dict.fromkeys(
                        (*bundle.product_document.constraints, constraint_note)
                    )
                ),
                "recommended_modules": grounded_modules,
                "decision_rationale": (
                    f"{bundle.product_document.decision_rationale} {grounding_note}".strip()
                ),
            }
        )
        return bundle.model_copy(
            update={
                "mission_brief": grounded_brief,
                "option_memo": grounded_memo,
                "product_document": grounded_product_document,
            }
        )

    def _apply_requested_modules_override(
        self,
        *,
        bundle: DecisionBundle,
        requested_modules: tuple[str, ...] | None,
    ) -> DecisionBundle:
        if not requested_modules:
            return bundle
        return bundle.model_copy(
            update={
                "option_memo": bundle.option_memo.model_copy(
                    update={
                        "modules": requested_modules,
                    }
                ),
                "product_document": bundle.product_document.model_copy(
                    update={
                        "recommended_modules": requested_modules,
                    }
                ),
            }
        )

    def _ground_modules_to_inventory(
        self,
        candidate_modules: tuple[str, ...],
        *,
        raw_request: str,
        inventory: tuple[str, ...],
    ) -> tuple[str, ...]:
        grounded: list[str] = []
        for candidate in candidate_modules:
            normalized = self._normalize_module_token(candidate)
            if not normalized:
                continue
            if normalized in inventory:
                grounded.append(normalized)
                continue
            matches = self._match_repo_modules(
                candidate=normalized,
                raw_request=raw_request,
                inventory=inventory,
            )
            if matches:
                grounded.extend(matches)
            else:
                grounded.append(normalized)
        return tuple(dict.fromkeys(grounded))

    def _explicit_product_scope_modules(
        self,
        *,
        anchor_text: str,
        inventory: tuple[str, ...],
    ) -> tuple[str, ...]:
        anchor_tokens = set(self._module_tokens(anchor_text))
        if not anchor_tokens:
            return ()
        explicit: list[str] = []
        for module_name in inventory:
            aliases = _PRODUCT_SCOPE_EXPLICIT_ALIASES.get(
                module_name,
                (module_name, module_name.rstrip("s")),
            )
            alias_tokens = {
                self._normalize_module_token(alias)
                for alias in aliases
                if self._normalize_module_token(alias)
            }
            if alias_tokens & anchor_tokens:
                explicit.append(module_name)
        return tuple(dict.fromkeys(explicit))

    def _filter_internal_product_modules(
        self,
        grounded_modules: tuple[str, ...],
        *,
        explicit_product_modules: tuple[str, ...],
        anchor_text: str,
        inventory: tuple[str, ...],
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if not grounded_modules:
            return grounded_modules, ()
        explicit_set = set(explicit_product_modules)
        if not explicit_set:
            return grounded_modules, ()
        inventory_set = set(inventory)
        filtered: list[str] = []
        deferred: list[str] = []
        for module_name in grounded_modules:
            explicitly_requested = self._module_is_explicitly_requested(module_name, anchor_text)
            if module_name in explicit_set or explicitly_requested:
                filtered.append(module_name)
                continue
            if module_name in inventory_set and module_name not in _INTERNAL_PRODUCT_SCOPE_MODULES:
                filtered.append(module_name)
                continue
            deferred.append(module_name)
        if filtered:
            return tuple(dict.fromkeys(filtered)), tuple(dict.fromkeys(deferred))
        return grounded_modules, ()

    def _module_is_explicitly_requested(self, module_name: str, anchor_text: str) -> bool:
        explicit_modules = self._explicit_product_scope_modules(
            anchor_text=anchor_text,
            inventory=(module_name,),
        )
        return module_name in explicit_modules

    def _match_repo_modules(
        self,
        *,
        candidate: str,
        raw_request: str,
        inventory: tuple[str, ...],
    ) -> tuple[str, ...]:
        candidate_tokens = self._module_tokens(candidate)
        if not candidate_tokens:
            return ()
        request_tokens = self._module_tokens(raw_request)
        inventory_set = set(inventory)
        scores = {module_name: 0 for module_name in inventory}
        positions = {module_name: len(candidate_tokens) + 1 for module_name in inventory}

        for index, token in enumerate(candidate_tokens):
            for mapped_module in _MODULE_GROUNDING_ALIASES.get(token, ()):
                if mapped_module in inventory_set:
                    scores[mapped_module] += 3
                    positions[mapped_module] = min(positions[mapped_module], index)

        for module_name in inventory:
            module_tokens = {module_name, module_name.rstrip("s")}
            for index, token in enumerate(candidate_tokens):
                token_variants = {token, token.rstrip("s"), f"{token}s"}
                if module_tokens & token_variants:
                    scores[module_name] += 4
                    positions[module_name] = min(positions[module_name], index)
                elif len(token) >= 4 and (token in module_name or module_name in token):
                    scores[module_name] += 2
                    positions[module_name] = min(positions[module_name], index)
            if module_name in request_tokens or module_name.rstrip("s") in request_tokens:
                scores[module_name] += 1

        matched = [
            module_name
            for module_name, score in sorted(
                scores.items(),
                key=lambda item: (-item[1], positions[item[0]], item[0]),
            )
            if score >= 3
        ]
        return tuple(matched[:3])

    def _module_tokens(self, value: str) -> tuple[str, ...]:
        normalized = self._normalize_module_token(value)
        if not normalized:
            return ()
        return tuple(token for token in normalized.split("_") if token)

    def _normalize_module_token(self, value: str) -> str:
        normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower())
        return normalized.strip("_")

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
        requested_modules = self._resolve_requested_modules(module=module, modules=modules)
        requested_template = self._resolve_requested_plan_template(plan_template)
        placeholder_record = MissionRecord(
            mission_snapshot=self._mission_service.snapshot(mission),
            raw_request=normalized_request,
            planning_modules=requested_modules,
            planning_template=requested_template,
            acceptance_summary=AcceptanceSummary(
                accepted=False,
                notes=("strategy and product convergence in progress",),
            ),
            governance_summary=GovernanceSummary(),
            artifact_refs=MissionArtifactRefs(),
        )
        self._missions[mission.mission_id] = mission
        self._records[mission.mission_id] = placeholder_record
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
        self._emit_stage_started(
            mission.mission_id,
            stage_id="strategy_product_convergence",
            stage_kind="convergence",
            summary="Strategy and product convergence has started.",
            next_action="wait_for_gate_a_review_package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
        )
        self._persist_mission_state(mission.mission_id)

        def progress_callback(progress: dict[str, str]) -> None:
            role_id = progress.get("role_id", "unknown_role")
            role_name = progress.get("role_name", role_id)
            progress_status = progress.get("status", "started")
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="strategy_product_convergence",
                stage_kind="convergence",
                role_id=role_id,
                role_name=role_name,
                progress_status=progress_status,
                summary=(
                    f"{role_name} {progress_status} during strategy/product convergence."
                ),
                next_action="wait_for_gate_a_review_package",
                api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)

        try:
            bundle = self._decision_service.build_bundle(
                normalized_request,
                progress_callback=progress_callback,
            )
        except Exception:
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="strategy_product_convergence",
                stage_kind="convergence",
                role_id="strategy_product_convergence",
                role_name="Strategy/Product Convergence",
                progress_status="failed",
                summary=(
                    "Strategy and product convergence failed before the Gate A review "
                    "package was ready."
                ),
                next_action="inspect_failure_reason",
                api_path=f"/api/v1/missions/{mission.mission_id}/timeline",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)
            raise
        bundle = self._ground_decision_bundle_modules(
            bundle=bundle,
            raw_request=normalized_request,
            requested_modules=requested_modules,
        )
        bundle = self._apply_requested_modules_override(
            bundle=bundle,
            requested_modules=requested_modules,
        )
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
            audit_artifact_id=f"gate_a_review_markdown_audit:{mission.mission_id}",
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
                include_role_prompts=False,
                include_pending_placeholders=False,
            ),
            audit_markdown=self._render_gate_a_markdown(
                mission_id=mission.mission_id,
                strategic_intent=bundle.strategic_intent,
                strategic_cards=bundle.strategic_cards,
                product_document=bundle.product_document,
                brief=bundle.mission_brief,
                cards=bundle.cards,
                option_memo=bundle.option_memo,
                revision_comments=(),
                include_role_prompts=True,
                include_pending_placeholders=True,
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
                gate_a_markdown_audit_id=(
                    f"gate_a_review_markdown_audit:{mission.mission_id}"
                ),
            ),
        )
        self._missions[mission.mission_id] = mission
        self._records[mission.mission_id] = record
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
        gate_a_artifact_refs = self._gate_review_artifact_refs(
            GateName.GATE_A,
            record.artifact_refs,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="gate_a_review_package",
            summary="Gate A review package is ready.",
            artifact_refs=gate_a_artifact_refs,
            next_action="review_gate_a",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
            payload={"gate_id": GateName.GATE_A.value},
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="strategy_product_convergence",
            stage_kind="convergence",
            summary="Strategic intent, product document, and Gate A review package are complete.",
            artifact_refs=gate_a_artifact_refs,
            next_action="review_gate_a",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
        )
        self._record_event(
            mission.mission_id,
            "gate:pending",
            {"gate_id": GateName.GATE_A.value},
        )
        self._emit_approval_requested(
            mission.mission_id,
            gate=GateName.GATE_A,
            summary="Gate A is waiting for human approval.",
            artifact_refs=gate_a_artifact_refs,
            next_action="approve_revise_or_reject_gate_a",
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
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
        existing_record = self.get_mission(mission_id)
        if decision.gate == GateName.GATE_B and decision.action == GateAction.APPROVE:
            review_package = self._build_gate_review_package(mission_id, GateName.GATE_B)
            if not isinstance(review_package, GateBReviewPackage):
                raise MissionControlError(
                    f"mission {mission_id!r} does not have a valid Gate B review package"
                )
            ready_for_approval, blockers = self._evaluate_gate_b_readiness(
                review_package.gate_b_checklist
            )
            if not ready_for_approval:
                raise MissionControlError(
                    "Gate B approval is blocked by unresolved checklist items: "
                    + "; ".join(blockers)
                )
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
        approval_summary, next_action, next_stage_id = self._approval_resolution_signal(decision)
        signal_refs = self._gate_review_artifact_refs(decision.gate, existing_record.artifact_refs)
        self._emit_approval_resolved(
            mission_id,
            gate=decision.gate,
            action=decision.action,
            summary=approval_summary,
            artifact_refs=signal_refs,
            next_action=next_action,
            phase=mission.phase.value,
            payload={"comments": decision.comments},
        )
        if next_stage_id is not None:
            stage_kind = (
                "planning"
                if next_stage_id == "planning_contracts_ready"
                else "convergence"
            )
            self._emit_stage_started(
                mission_id,
                stage_id=next_stage_id,
                stage_kind=stage_kind,
                summary=f"{next_stage_id.replace('_', ' ')} has started.",
                artifact_refs=signal_refs,
                next_action=next_action,
                phase=mission.phase.value,
            )
        self._persist_mission_state(mission_id)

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

    def get_stage_statuses(self, mission_id: str) -> dict[str, object]:
        record = self.get_mission(mission_id)
        current_stage_id = self._current_stage_code(record)
        current_stage_index = self._stage_index(current_stage_id)
        blocked_by = self._pending_stage_blocker(record)
        stages: list[dict[str, object]] = []

        for index, (stage_id, stage_name) in enumerate(self._stage_definitions()):
            stage_status = self._stage_status_for_index(
                record,
                stage_id=stage_id,
                stage_index=index,
                current_stage_index=current_stage_index,
            )
            stage_blocker = (
                blocked_by
                if blocked_by is not None
                and stage_status == "not_started"
                and index > current_stage_index
                else None
            )
            stages.append(
                {
                    "stage": stage_id,
                    "name": stage_name,
                    "status": stage_status,
                    "main_artifact_id": self._stage_main_artifact_id(
                        record.artifact_refs,
                        stage_id=stage_id,
                    ),
                    "approval_id": self._stage_approval_id(
                        mission_id=mission_id,
                        current_gate=record.mission_snapshot.current_gate,
                        stage_id=stage_id,
                        stage_status=stage_status,
                    ),
                    "blocked_by": stage_blocker,
                }
            )

        return {
            "mission_id": mission_id,
            "stages": tuple(stages),
        }

    def list_approvals(
        self,
        *,
        status: str | None = None,
        mission_id: str | None = None,
    ) -> dict[str, object]:
        requested_status = status.strip() if isinstance(status, str) else None
        items: list[dict[str, object]] = []

        records = (
            (self.get_mission(mission_id),)
            if mission_id is not None
            else self.list_missions()
        )
        for record in records:
            for gate in self._approval_gates_for_record(record):
                summary = self._build_approval_summary(record, gate)
                if summary is None:
                    continue
                if (
                    requested_status is not None
                    and summary.get("status") != requested_status
                ):
                    continue
                items.append(summary)

        ordered = sorted(
            items,
            key=lambda item: (
                item.get("mission_id", ""),
                item.get("stage", ""),
                item.get("approval_id", ""),
            ),
        )
        return {"items": tuple(ordered)}

    def get_approval(self, approval_id: str) -> dict[str, object]:
        mission_id, gate = self._parse_gate_approval_id(approval_id)
        record = self.get_mission(mission_id)
        summary = self._build_approval_summary(record, gate)
        if summary is None:
            raise MissionNotFoundError(f"approval {approval_id!r} not found")

        packet = self.get_gate_packet(mission_id, gate)
        checklist = self._build_approval_checklist(packet)
        return {
            **summary,
            "summary": packet.summary,
            "artifact_type": self._approval_artifact_type(gate),
            "artifact_refs": self._gate_review_artifact_refs(gate, record.artifact_refs),
            "allowed_decisions": tuple(action.value for action in packet.allowed_actions),
            "checklist": checklist,
        }

    def get_execution_summary(self, mission_id: str) -> dict[str, object]:
        record = self.get_mission(mission_id)
        task_tree = self._safe_task_tree(mission_id)
        contracts = self._safe_task_contracts(mission_id)
        execution_reports = self._safe_execution_reports(mission_id)
        qa_reports = self._safe_qa_reports(mission_id)

        nodes_by_id = {
            node.task_id: node
            for node in task_tree.nodes
        } if task_tree is not None else {}
        contracts_by_id = {contract.task_id: contract for contract in contracts}
        execution_by_id = {report.task_id: report for report in execution_reports}
        qa_by_id = {report.task_id: report for report in qa_reports}

        leaf_task_ids = tuple(
            node.task_id
            for node in nodes_by_id.values()
            if node.node_type == TaskNodeType.LEAF
        ) or tuple(contracts_by_id)
        task_rows: list[dict[str, object]] = []
        counts = {
            "completed": 0,
            "running": 0,
            "blocked": 0,
            "failed": 0,
            "not_started": 0,
        }

        for task_id in leaf_task_ids:
            contract = contracts_by_id.get(task_id)
            task_status = self._execution_task_status(
                record=record,
                execution_report=execution_by_id.get(task_id),
                qa_report=qa_by_id.get(task_id),
            )
            counts[task_status] += 1
            node = nodes_by_id.get(task_id)
            task_rows.append(
                {
                    "task_id": task_id,
                    "title": (
                        contract.title
                        if contract is not None
                        else node.name
                        if node is not None
                        else task_id
                    ),
                    "module": contract.module if contract is not None else None,
                    "status": task_status,
                }
            )

        total_tasks = len(leaf_task_ids)
        overall_status = self._overall_execution_status(total_tasks=total_tasks, counts=counts)
        current_tasks = tuple(
            task
            for task in task_rows
            if task["status"] != "completed"
        )
        summary = self._execution_summary_text(total_tasks=total_tasks, counts=counts)
        return {
            "mission_id": mission_id,
            "status": overall_status,
            "summary": summary,
            "total_tasks": total_tasks,
            **counts,
            "current_tasks": current_tasks,
        }

    def get_integrity_summary(self, mission_id: str) -> dict[str, object]:
        runtime_health = self.get_runtime_health(mission_id)
        executor_kind = self._configured_executor_kind()
        mock_or_stub_detected = executor_kind == "stub"
        silent_fallback_detected = False
        issues: list[str] = []

        if mock_or_stub_detected:
            issues.append(
                "configured executor is a stub; "
                "front-end integrity is not production-grade"
            )
        elif executor_kind in {"disabled", "unconfigured"}:
            issues.append("no real executor is configured for this runtime")

        if runtime_health.severity == RuntimeHealthSeverity.CRITICAL:
            issues.append(runtime_health.summary)
            status = "failed"
        elif mock_or_stub_detected or silent_fallback_detected:
            status = "failed"
        elif (
            executor_kind in {"disabled", "unconfigured"}
            or runtime_health.severity == RuntimeHealthSeverity.WARNING
        ):
            if runtime_health.severity == RuntimeHealthSeverity.WARNING:
                issues.append(runtime_health.summary)
            status = "warning"
        else:
            status = "passed"

        summary = (
            "; ".join(issues)
            if issues
            else "real executor configured and runtime health is within acceptable bounds"
        )
        return {
            "mission_id": mission_id,
            "real_ai_required": True,
            "mock_or_stub_detected": mock_or_stub_detected,
            "silent_fallback_detected": silent_fallback_detected,
            "status": status,
            "runtime_health_severity": runtime_health.severity.value,
            "configured_executor_kind": executor_kind,
            "summary": summary,
            "issues": tuple(issues),
        }

    def list_artifact_library(
        self,
        mission_id: str,
        *,
        artifact_type: str | None = None,
    ) -> dict[str, object]:
        record = self.get_mission(mission_id)
        current_artifact_ids = self._signal_artifact_refs(
            *record.artifact_refs.model_dump(mode="python").values()
        )
        items = [
            self._build_artifact_library_item(
                record.mission_snapshot.mission_id,
                artifact_id,
                current_artifact_ids=current_artifact_ids,
            )
            for artifact_id in record.mission_snapshot.artifact_ids
            if self._artifact_store.exists(artifact_id)
        ]
        if artifact_type is not None:
            normalized_type = artifact_type.strip()
            items = [
                item for item in items if item["artifact_type"] == normalized_type
            ]
        ordered = tuple(
            sorted(
                items,
                key=lambda item: (item["created_at"], item["artifact_id"]),
                reverse=True,
            )
        )
        return {"mission_id": mission_id, "items": ordered}

    def get_artifact_detail(self, artifact_id: str) -> dict[str, object]:
        artifact_record = self._artifact_record(artifact_id)
        mission_id = self._artifact_owner_mission_id(artifact_id)
        current_artifact_ids = (
            self._current_artifact_ids_for_mission(mission_id)
            if mission_id is not None
            else ()
        )
        content_format = self._artifact_content_format(artifact_record.artifact.content)
        return {
            "artifact_id": artifact_id,
            "mission_id": mission_id,
            "artifact_type": artifact_record.artifact.artifact_type,
            "title": self._artifact_title(
                artifact_record.artifact.artifact_type,
                artifact_record.artifact.content,
                artifact_id=artifact_id,
            ),
            "lineage_id": self._artifact_lineage_id(artifact_id),
            "lineage_version": self._artifact_lineage_version(artifact_id),
            "current": artifact_id in current_artifact_ids,
            "produced_by": artifact_record.artifact.produced_by,
            "created_at": artifact_record.artifact.created_at,
            "content_format": content_format,
            "content": artifact_record.artifact.content,
        }

    def get_artifact_versions(self, artifact_id: str) -> dict[str, object]:
        mission_id = self._artifact_owner_mission_id(artifact_id)
        versions = self._artifact_lineage_versions(artifact_id, mission_id=mission_id)
        return {
            "artifact_id": artifact_id,
            "mission_id": mission_id,
            "lineage_id": self._artifact_lineage_id(artifact_id),
            "versions": versions,
        }

    def export_artifact(self, artifact_id: str, *, format: str = "json") -> dict[str, object]:
        detail = self.get_artifact_detail(artifact_id)
        export_format = format.strip().lower() or "json"
        content, media_type = self._export_artifact_content(
            artifact_id=artifact_id,
            detail=detail,
            format=export_format,
        )
        return {
            "artifact_id": artifact_id,
            "mission_id": detail["mission_id"],
            "format": export_format,
            "media_type": media_type,
            "content": content,
        }

    def get_artifact_diff(
        self,
        artifact_id: str,
        *,
        from_version: int | None = None,
        to_version: int | None = None,
    ) -> dict[str, object]:
        mission_id = self._artifact_owner_mission_id(artifact_id)
        lineage_members = self._artifact_lineage_members(artifact_id, mission_id=mission_id)
        if not lineage_members:
            raise MissionArtifactError(f"artifact {artifact_id!r} is missing from the store")

        available_versions = {
            self._artifact_lineage_version(member.artifact.artifact_id): member
            for member in lineage_members
        }
        if from_version is None or to_version is None:
            ordered_versions = sorted(available_versions)
            if len(ordered_versions) < 2:
                version = ordered_versions[0]
                return {
                    "artifact_id": artifact_id,
                    "mission_id": mission_id,
                    "lineage_id": self._artifact_lineage_id(artifact_id),
                    "from_version": version,
                    "to_version": version,
                    "diff_format": "unified",
                    "diff": "",
                    "summary": "artifact lineage has only one version",
                }
            from_version = ordered_versions[-2]
            to_version = ordered_versions[-1]

        if from_version not in available_versions or to_version not in available_versions:
            raise MissionArtifactError(
                "artifact diff requested unknown lineage version"
            )

        from_record = available_versions[from_version]
        to_record = available_versions[to_version]
        from_lines = self._artifact_json_lines(from_record.artifact.content)
        to_lines = self._artifact_json_lines(to_record.artifact.content)
        diff = "\n".join(
            difflib.unified_diff(
                from_lines,
                to_lines,
                fromfile=from_record.artifact.artifact_id,
                tofile=to_record.artifact.artifact_id,
                lineterm="",
            )
        )
        return {
            "artifact_id": artifact_id,
            "mission_id": mission_id,
            "lineage_id": self._artifact_lineage_id(artifact_id),
            "from_version": from_version,
            "to_version": to_version,
            "diff_format": "unified",
            "diff": diff,
            "summary": (
                f"diff between lineage version {from_version} and {to_version}"
            ),
        }

    def get_reviews_summary(self, mission_id: str) -> dict[str, object]:
        chain = self.get_upward_review_chain(mission_id)
        governance = self.get_governance(mission_id)
        integrity = self.get_integrity_summary(mission_id)
        items = [
            {
                "review_id": f"{mission_id}:{layer.layer_id}",
                "type": layer.review_kind.value,
                "status": self._review_status_from_upward(layer.status),
                "title": layer.role,
                "summary": layer.summary,
                "artifact_refs": layer.artifact_refs,
            }
            for layer in chain.layers
        ]
        pending_proposals = tuple(
            proposal for proposal in governance.proposals if proposal.status.value == "pending"
        )
        if governance.proposals:
            items.append(
                {
                    "review_id": f"{mission_id}:governance",
                    "type": "governance",
                    "status": (
                        "blocked" if pending_proposals else "passed"
                    ),
                    "title": "Governance Review",
                    "summary": (
                        f"{len(pending_proposals)} pending governance proposals"
                        if pending_proposals
                        else "governance proposals have been resolved"
                    ),
                    "artifact_refs": tuple(
                        proposal.proposal_id for proposal in governance.proposals
                    ),
                }
            )
        status = self._review_summary_status(
            chain=chain,
            integrity_status=str(integrity["status"]),
            has_pending_governance=bool(pending_proposals),
        )
        return {
            "mission_id": mission_id,
            "status": status,
            "final_decision": self._strategic_final_decision(
                chain=chain,
                integrity_status=str(integrity["status"]),
                has_pending_governance=bool(pending_proposals),
            ),
            "items": tuple(items),
        }

    def get_strategic_validation(self, mission_id: str) -> dict[str, object]:
        chain = self.get_upward_review_chain(mission_id)
        integrity = self.get_integrity_summary(mission_id)
        governance = self.get_governance(mission_id)
        layer_map = {layer.layer_id: layer for layer in chain.layers}
        l4 = layer_map.get("L4")
        l3 = layer_map.get("L3")
        l2 = layer_map.get("L2")
        repository_report = self._safe_repository_qa_report(mission_id)
        pending_proposals = any(
            proposal.status.value == "pending" for proposal in governance.proposals
        )

        verification_summary = {
            "all_task_contracts_satisfied": (
                l4 is not None and l4.status == ReviewStatus.PASS
            ),
            "all_required_tests_present": (
                repository_report is None or repository_report.status == QAStatus.PASS
            ),
            "all_required_docs_present": (
                repository_report is None or repository_report.status == QAStatus.PASS
            ),
        }
        validation_summary = {
            "matches_strategic_intent": (
                l2 is not None and l2.status == ReviewStatus.PASS
            ),
            "matches_product_document": (
                l2 is not None and l2.status == ReviewStatus.PASS
            ),
            "matches_architecture_document": (
                l3 is not None and l3.status == ReviewStatus.PASS
            ),
            "mock_or_stub_detected": bool(integrity["mock_or_stub_detected"]),
        }
        status = self._review_summary_status(
            chain=chain,
            integrity_status=str(integrity["status"]),
            has_pending_governance=pending_proposals,
        )
        return {
            "mission_id": mission_id,
            "status": status,
            "final_decision": self._strategic_final_decision(
                chain=chain,
                integrity_status=str(integrity["status"]),
                has_pending_governance=pending_proposals,
            ),
            "verification_summary": verification_summary,
            "validation_summary": validation_summary,
        }

    def _build_artifact_library_item(
        self,
        mission_id: str,
        artifact_id: str,
        *,
        current_artifact_ids: tuple[str, ...],
    ) -> dict[str, object]:
        artifact_record = self._artifact_record(artifact_id)
        artifact = artifact_record.artifact
        return {
            "artifact_id": artifact_id,
            "mission_id": mission_id,
            "artifact_type": artifact.artifact_type,
            "title": self._artifact_title(
                artifact.artifact_type,
                artifact.content,
                artifact_id=artifact_id,
            ),
            "stage": self._artifact_stage_code(
                artifact.artifact_type,
                artifact.content,
                artifact_id=artifact_id,
            ),
            "lineage_id": self._artifact_lineage_id(artifact_id),
            "lineage_version": self._artifact_lineage_version(artifact_id),
            "status": (
                "current"
                if artifact_id in current_artifact_ids
                else "superseded"
            ),
            "produced_by": artifact.produced_by,
            "created_at": artifact.created_at,
        }

    def _artifact_record(self, artifact_id: str) -> ArtifactRecord:
        try:
            return self._artifact_store.get(artifact_id)
        except ArtifactNotFoundError as exc:
            raise MissionArtifactError(
                f"artifact {artifact_id!r} is missing from the store"
            ) from exc

    def _artifact_owner_mission_id(self, artifact_id: str) -> str | None:
        for mission_id, record in self._records.items():
            if artifact_id in record.mission_snapshot.artifact_ids:
                return mission_id
        return None

    def _current_artifact_ids_for_mission(self, mission_id: str) -> tuple[str, ...]:
        record = self._records.get(mission_id)
        if record is None:
            return ()
        return self._signal_artifact_refs(
            *record.artifact_refs.model_dump(mode="python").values()
        )

    def _artifact_content_format(self, content: dict[str, object]) -> str:
        format_name = content.get("format")
        if format_name == "markdown" or isinstance(content.get("markdown"), str):
            return "markdown"
        return "json"

    def _artifact_stage_code(
        self,
        artifact_type: str,
        content: dict[str, object],
        *,
        artifact_id: str,
    ) -> str | None:
        if artifact_type == "strategic_intent":
            return "S0"
        if artifact_type in {
            "mission_brief",
            "product_document",
            "option_memo",
        }:
            return "S1"
        if artifact_type in {
            "architecture_document",
            "product_execution_mapping",
            "oss_leverage_memo",
        }:
            return "S2"
        if artifact_type in {"goal_brief", "task_tree", "task_contract"}:
            return "S3"
        if artifact_type in {"execution_report", "qa_report"}:
            return "S4"
        if artifact_type in {
            "repository_qa_report",
            "branch_acceptance_report",
            "module_delivery_bundle",
            "acceptance_note",
            "skill_proposal",
        }:
            return "S5"
        if artifact_id.startswith("strategic_viewpoint_cards:"):
            return "S0"
        if artifact_id.startswith("viewpoint_cards:") or artifact_id.startswith(
            "gate_a_review_markdown:"
        ):
            return "S1"
        if artifact_id.startswith("architecture_viewpoint_cards:") or artifact_id.startswith(
            "gate_b_review_markdown:"
        ):
            return "S2"
        gate = content.get("gate")
        if gate == GateName.GATE_A.value:
            return "S1"
        if gate == GateName.GATE_B.value:
            return "S2"
        if gate == GateName.GATE_C.value:
            return "S5"
        return None

    def _artifact_title(
        self,
        artifact_type: str,
        content: dict[str, object],
        *,
        artifact_id: str,
    ) -> str:
        explicit_title = content.get("title")
        if isinstance(explicit_title, str) and explicit_title.strip():
            return explicit_title.strip()

        if artifact_type == "strategic_intent":
            return "Strategic Intent"
        if artifact_type == "mission_brief":
            return "Mission Brief"
        if artifact_type == "goal_brief":
            return "Goal Brief"
        if artifact_type == "product_document":
            return "Product Document"
        if artifact_type == "architecture_document":
            return "Architecture Document"
        if artifact_type == "product_execution_mapping":
            return "Product Execution Mapping"
        if artifact_type == "oss_leverage_memo":
            return "OSS Leverage Memo"
        if artifact_type == "option_memo":
            return "Option Memo"
        if artifact_type == "task_tree":
            return "Task Tree"
        if artifact_type == "task_contract":
            task_id = content.get("task_id")
            if isinstance(task_id, str) and task_id.strip():
                return f"Task Contract {task_id.strip()}"
            return "Task Contract"
        if artifact_type == "execution_report":
            task_id = content.get("task_id")
            if isinstance(task_id, str) and task_id.strip():
                return f"Execution Report {task_id.strip()}"
            return "Execution Report"
        if artifact_type == "qa_report":
            task_id = content.get("task_id")
            if isinstance(task_id, str) and task_id.strip():
                return f"QA Report {task_id.strip()}"
            return "QA Report"
        if artifact_type == "repository_qa_report":
            return "Repository QA Report"
        if artifact_type == "branch_acceptance_report":
            branch_task_id = content.get("branch_task_id")
            if isinstance(branch_task_id, str) and branch_task_id.strip():
                return f"Branch Acceptance {branch_task_id.strip()}"
            return "Branch Acceptance Report"
        if artifact_type == "module_delivery_bundle":
            module_name = content.get("module")
            if isinstance(module_name, str) and module_name.strip():
                return f"Module Delivery Bundle {module_name.strip()}"
            return "Module Delivery Bundle"
        if artifact_type == "acceptance_note":
            return "Acceptance Note"
        if artifact_type == "skill_proposal":
            proposal_title = content.get("title")
            if isinstance(proposal_title, str) and proposal_title.strip():
                return proposal_title.strip()
            return "Governance Proposal"

        if artifact_id.startswith("strategic_viewpoint_cards:"):
            return "Strategic Viewpoint Cards"
        if artifact_id.startswith("viewpoint_cards:"):
            return "Product Viewpoint Cards"
        if artifact_id.startswith("architecture_viewpoint_cards:"):
            return "Architecture Viewpoint Cards"

        gate = content.get("gate")
        view = content.get("view")
        if isinstance(gate, str) and gate.strip():
            gate_label = gate.strip().replace("_", " ").title()
            if isinstance(view, str) and view.strip():
                return f"{gate_label} {view.strip().title()} Markdown"
            return f"{gate_label} Markdown"
        return artifact_type.replace("_", " ").title()

    def _artifact_lineage_id(self, artifact_id: str) -> str:
        return re.sub(r":rev:\d+$", "", artifact_id)

    def _artifact_lineage_version(self, artifact_id: str) -> int:
        match = re.search(r":rev:(\d+)$", artifact_id)
        if match is None:
            return 1
        return int(match.group(1)) + 1

    def _artifact_lineage_members(
        self,
        artifact_id: str,
        *,
        mission_id: str | None = None,
    ) -> tuple[ArtifactRecord, ...]:
        lineage_id = self._artifact_lineage_id(artifact_id)
        candidate_ids: tuple[str, ...]
        if mission_id is not None and mission_id in self._records:
            record = self._records[mission_id]
            candidate_ids = tuple(
                item
                for item in record.mission_snapshot.artifact_ids
                if self._artifact_lineage_id(item) == lineage_id
                and self._artifact_store.exists(item)
            )
        else:
            candidate_ids = tuple(
                record.artifact.artifact_id
                for record in self._artifact_store.list()
                if self._artifact_lineage_id(record.artifact.artifact_id) == lineage_id
            )

        members = [self._artifact_record(candidate_id) for candidate_id in candidate_ids]
        ordered = sorted(
            members,
            key=lambda member: (
                self._artifact_lineage_version(member.artifact.artifact_id),
                member.artifact.created_at,
                member.artifact.artifact_id,
            ),
        )
        return tuple(ordered)

    def _artifact_lineage_versions(
        self,
        artifact_id: str,
        *,
        mission_id: str | None = None,
    ) -> tuple[dict[str, object], ...]:
        members = self._artifact_lineage_members(artifact_id, mission_id=mission_id)
        if not members:
            raise MissionArtifactError(f"artifact {artifact_id!r} is missing from the store")

        if mission_id is not None:
            current_artifact_ids = set(self._current_artifact_ids_for_mission(mission_id))
        else:
            latest_version = max(
                self._artifact_lineage_version(member.artifact.artifact_id)
                for member in members
            )
            current_artifact_ids = {
                member.artifact.artifact_id
                for member in members
                if self._artifact_lineage_version(member.artifact.artifact_id)
                == latest_version
            }

        return tuple(
            {
                "artifact_id": member.artifact.artifact_id,
                "lineage_version": self._artifact_lineage_version(
                    member.artifact.artifact_id
                ),
                "status": (
                    "current"
                    if member.artifact.artifact_id in current_artifact_ids
                    else "superseded"
                ),
                "created_at": member.artifact.created_at,
            }
            for member in members
        )

    def _export_artifact_content(
        self,
        *,
        artifact_id: str,
        detail: dict[str, object],
        format: str,
    ) -> tuple[str, str]:
        if format == "json":
            return (
                json.dumps(
                    detail["content"],
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    default=str,
                ),
                "application/json",
            )

        if format != "markdown":
            raise MissionArtifactError("artifact export format must be json or markdown")

        content = detail["content"]
        if (
            detail["content_format"] == "markdown"
            and isinstance(content, dict)
            and isinstance(content.get("markdown"), str)
        ):
            return content["markdown"], "text/markdown"

        rendered = [
            f"# {detail['title']}",
            "",
            f"- Artifact ID: `{artifact_id}`",
            f"- Artifact Type: `{detail['artifact_type']}`",
            "",
            "```json",
            json.dumps(content, ensure_ascii=False, indent=2, sort_keys=True, default=str),
            "```",
        ]
        return "\n".join(rendered), "text/markdown"

    def _artifact_json_lines(self, content: dict[str, object]) -> list[str]:
        return json.dumps(
            content,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            default=str,
        ).splitlines()

    def _review_status_from_upward(self, status: ReviewStatus) -> str:
        if status == ReviewStatus.PASS:
            return "passed"
        if status == ReviewStatus.FAIL:
            return "failed"
        return "blocked"

    def _review_summary_status(
        self,
        *,
        chain: UpwardReviewChain,
        integrity_status: str,
        has_pending_governance: bool,
    ) -> str:
        if has_pending_governance:
            return "blocked"
        if chain.overall_status == ReviewStatus.FAIL or integrity_status == "failed":
            return "failed"
        if chain.overall_status == ReviewStatus.BLOCKED:
            return "blocked"
        if integrity_status == "warning":
            return "warning"
        return "passed"

    def _strategic_final_decision(
        self,
        *,
        chain: UpwardReviewChain,
        integrity_status: str,
        has_pending_governance: bool,
    ) -> str:
        if has_pending_governance or chain.overall_status == ReviewStatus.BLOCKED:
            return "blocked"
        if chain.overall_status == ReviewStatus.FAIL or integrity_status == "failed":
            return "rework_required"
        if integrity_status == "warning":
            return "review_required"
        return "strategically_accepted"

    def _safe_repository_qa_report(
        self,
        mission_id: str,
    ) -> RepositoryQAReport | None:
        try:
            return self.get_repository_qa_report(mission_id)
        except MissionArtifactError:
            return None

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

    def _stage_definitions(self) -> tuple[tuple[str, str], ...]:
        return (
            ("S0", "Strategic Input"),
            ("S1", "Product Convergence"),
            ("S2", "Architecture Convergence"),
            ("S3", "Planning & Contracts"),
            ("S4", "Atomic Execution"),
            ("S5", "Review & Strategic Acceptance"),
        )

    def _stage_index(self, stage_id: str) -> int:
        for index, (candidate, _) in enumerate(self._stage_definitions()):
            if candidate == stage_id:
                return index
        raise MissionControlError(f"unknown stage id {stage_id!r}")

    def _current_stage_code(self, record: MissionRecord) -> str:
        phase = record.mission_snapshot.phase.value
        if phase == "understanding":
            return "S0"
        if phase in {"deciding", "gate_a_pending"}:
            return "S1"
        if phase in {"architecting", "gate_b_pending"}:
            return "S2"
        if phase == "planning":
            return "S3"
        if phase == "executing":
            return "S4"
        return "S5"

    def _stage_status_for_index(
        self,
        record: MissionRecord,
        *,
        stage_id: str,
        stage_index: int,
        current_stage_index: int,
    ) -> str:
        mission_status = record.mission_snapshot.status.value
        phase = record.mission_snapshot.phase.value
        current_gate = record.mission_snapshot.current_gate
        if mission_status == "completed":
            return "completed"
        if mission_status == "rejected":
            return "failed" if stage_index >= current_stage_index else "completed"
        if stage_index < current_stage_index:
            return "completed"
        if stage_index > current_stage_index:
            return "not_started"
        if (
            (stage_id == "S1" and current_gate == GateName.GATE_A)
            or (stage_id == "S2" and current_gate == GateName.GATE_B)
            or (stage_id == "S5" and current_gate == GateName.GATE_C)
        ):
            return "waiting_human_approval"
        if phase == "completed":
            return "completed"
        return "running"

    def _pending_stage_blocker(self, record: MissionRecord) -> str | None:
        current_gate = record.mission_snapshot.current_gate
        if current_gate == GateName.GATE_A:
            return "product_document_approval_required"
        if current_gate == GateName.GATE_B:
            return "architecture_document_approval_required"
        if current_gate == GateName.GATE_C:
            return "governance_approval_required"
        return None

    def _stage_main_artifact_id(
        self,
        artifact_refs: MissionArtifactRefs,
        *,
        stage_id: str,
    ) -> str | None:
        if stage_id == "S0":
            return artifact_refs.strategic_intent_id or artifact_refs.mission_brief_id
        if stage_id == "S1":
            return artifact_refs.product_document_id
        if stage_id == "S2":
            return artifact_refs.architecture_document_id
        if stage_id == "S3":
            return artifact_refs.goal_brief_id or artifact_refs.task_tree_id
        if stage_id == "S4":
            return (
                artifact_refs.execution_report_ids[0]
                if artifact_refs.execution_report_ids
                else artifact_refs.task_tree_id
            )
        return (
            artifact_refs.repository_qa_report_id
            or (
                artifact_refs.module_delivery_bundle_ids[0]
                if artifact_refs.module_delivery_bundle_ids
                else None
            )
        )

    def _stage_approval_id(
        self,
        *,
        mission_id: str,
        current_gate: GateName | None,
        stage_id: str,
        stage_status: str,
    ) -> str | None:
        if stage_status != "waiting_human_approval" or current_gate is None:
            return None
        if stage_id == "S1" and current_gate == GateName.GATE_A:
            return f"{mission_id}:{current_gate.value}"
        if stage_id == "S2" and current_gate == GateName.GATE_B:
            return f"{mission_id}:{current_gate.value}"
        if stage_id == "S5" and current_gate == GateName.GATE_C:
            return f"{mission_id}:{current_gate.value}"
        return None

    def _approval_gates_for_record(self, record: MissionRecord) -> tuple[GateName, ...]:
        seen: list[GateName] = []
        for decision in record.mission_snapshot.gate_history:
            if decision.gate not in seen:
                seen.append(decision.gate)
        current_gate = record.mission_snapshot.current_gate
        if current_gate is not None and current_gate not in seen:
            seen.append(current_gate)
        return tuple(seen)

    def _approval_summary_status(
        self,
        record: MissionRecord,
        gate: GateName,
    ) -> str | None:
        if record.mission_snapshot.current_gate == gate:
            return "pending"
        decisions = [
            decision
            for decision in record.mission_snapshot.gate_history
            if decision.gate == gate
        ]
        if not decisions:
            return None
        decision = decisions[-1]
        if decision.action == GateAction.APPROVE:
            return "approved"
        if decision.action == GateAction.REVISE:
            return "revision_requested"
        return "rejected"

    def _build_approval_summary(
        self,
        record: MissionRecord,
        gate: GateName,
    ) -> dict[str, object] | None:
        approval_status = self._approval_summary_status(record, gate)
        if approval_status is None:
            return None
        mission_id = record.mission_snapshot.mission_id
        return {
            "approval_id": f"{mission_id}:{gate.value}",
            "mission_id": mission_id,
            "type": self._approval_type(gate),
            "status": approval_status,
            "gate": gate.value,
            "stage": self._approval_stage(gate),
            "title": self._approval_title(gate),
            "artifact_id": self._approval_artifact_id(record.artifact_refs, gate),
        }

    def _approval_type(self, gate: GateName) -> str:
        if gate == GateName.GATE_A:
            return "product_document_approval"
        if gate == GateName.GATE_B:
            return "architecture_document_approval"
        return "governance_approval"

    def _approval_stage(self, gate: GateName) -> str:
        if gate == GateName.GATE_A:
            return "S1"
        if gate == GateName.GATE_B:
            return "S2"
        return "S5"

    def _approval_title(self, gate: GateName) -> str:
        if gate == GateName.GATE_A:
            return "Approve Product Document"
        if gate == GateName.GATE_B:
            return "Approve Architecture Document"
        return "Approve Governance Review"

    def _approval_artifact_id(
        self,
        artifact_refs: MissionArtifactRefs,
        gate: GateName,
    ) -> str | None:
        if gate == GateName.GATE_A:
            return artifact_refs.product_document_id
        if gate == GateName.GATE_B:
            return artifact_refs.architecture_document_id
        return artifact_refs.goal_brief_id or artifact_refs.repository_qa_report_id

    def _approval_artifact_type(self, gate: GateName) -> str:
        if gate == GateName.GATE_A:
            return "product_document"
        if gate == GateName.GATE_B:
            return "architecture_document"
        return "governance_review"

    def _parse_gate_approval_id(self, approval_id: str) -> tuple[str, GateName]:
        mission_id, separator, gate_value = approval_id.rpartition(":")
        if not separator or not mission_id or not gate_value:
            raise MissionNotFoundError(f"approval {approval_id!r} not found")
        try:
            return mission_id, GateName(gate_value)
        except ValueError as exc:
            raise MissionNotFoundError(f"approval {approval_id!r} not found") from exc

    def _build_approval_checklist(
        self,
        packet: GatePacket,
    ) -> tuple[dict[str, object], ...]:
        review_package = packet.review_package
        if isinstance(review_package, GateAReviewPackage):
            product_document = review_package.product_document
            return (
                {
                    "key": "product_narrative",
                    "label": "产品叙事清楚",
                    "status": "passed" if product_document.product_narrative else "missing",
                    "detail": product_document.product_narrative,
                },
                {
                    "key": "user_stories",
                    "label": "用户故事完整",
                    "status": "passed" if product_document.user_stories else "missing",
                    "detail": (
                        f"user stories={len(product_document.user_stories)}"
                        if product_document.user_stories
                        else "no user story was generated"
                    ),
                },
                {
                    "key": "out_of_scope",
                    "label": "非目标明确",
                    "status": "passed" if product_document.out_of_scope else "attention",
                    "detail": (
                        " | ".join(product_document.out_of_scope)
                        if product_document.out_of_scope
                        else "out_of_scope is empty"
                    ),
                },
                {
                    "key": "acceptance_criteria",
                    "label": "成功标准明确",
                    "status": "passed" if product_document.acceptance_criteria else "missing",
                    "detail": (
                        " | ".join(product_document.acceptance_criteria)
                        if product_document.acceptance_criteria
                        else "acceptance_criteria is empty"
                    ),
                },
                {
                    "key": "key_risks",
                    "label": "风险约束明确",
                    "status": "passed" if product_document.key_risks else "attention",
                    "detail": (
                        " | ".join(product_document.key_risks)
                        if product_document.key_risks
                        else "key_risks is empty"
                    ),
                },
            )
        if isinstance(review_package, GateBReviewPackage):
            checklist = review_package.gate_b_checklist
            goal_alignment_ready = all(
                item.status == CoverageStatus.COVERED
                for item in checklist.goal_alignment
            )
            requirement_coverage_ready = all(
                item.status == CoverageStatus.COVERED
                for item in checklist.requirement_coverage
            )
            docs_ready = all(
                item.status == DocumentationStatus.PASS
                for item in checklist.documentation_check
            )
            risk_count = len(checklist.risk_assessment)
            return (
                {
                    "key": "goal_alignment",
                    "label": "目标对齐完成",
                    "status": "passed" if goal_alignment_ready else "attention",
                    "detail": f"items={len(checklist.goal_alignment)}",
                },
                {
                    "key": "requirement_coverage",
                    "label": "需求覆盖完成",
                    "status": "passed" if requirement_coverage_ready else "attention",
                    "detail": f"items={len(checklist.requirement_coverage)}",
                },
                {
                    "key": "documentation_check",
                    "label": "文档约束通过",
                    "status": "passed" if docs_ready else "attention",
                    "detail": f"items={len(checklist.documentation_check)}",
                },
                {
                    "key": "risk_assessment",
                    "label": "风险已显式暴露",
                    "status": "passed" if risk_count == 0 else "attention",
                    "detail": f"open risks={risk_count}",
                },
            )
        if isinstance(review_package, GateCReviewPackage):
            pending_proposals = [
                proposal
                for proposal in review_package.proposals
                if proposal.status.value == "pending"
            ]
            upward_review_status = (
                review_package.upward_review_chain.overall_status.value
                if review_package.upward_review_chain is not None
                else "blocked"
            )
            return (
                {
                    "key": "upward_review_chain",
                    "label": "逐层审核已收口",
                    "status": upward_review_status,
                    "detail": (
                        review_package.upward_review_chain.overall_summary
                        if review_package.upward_review_chain is not None
                        else "upward review chain is unavailable"
                    ),
                },
                {
                    "key": "pending_proposals",
                    "label": "治理提案待决数量",
                    "status": "passed" if not pending_proposals else "attention",
                    "detail": f"pending proposals={len(pending_proposals)}",
                },
            )
        return ()

    def _safe_task_tree(self, mission_id: str) -> TaskTree | None:
        try:
            return self.get_task_tree(mission_id)
        except MissionArtifactError:
            return None

    def _safe_task_contracts(self, mission_id: str) -> tuple[TaskContract, ...]:
        try:
            return self.get_task_contracts(mission_id)
        except MissionArtifactError:
            return ()

    def _safe_execution_reports(self, mission_id: str) -> tuple[ExecutionReport, ...]:
        try:
            return self.get_execution_reports(mission_id)
        except MissionArtifactError:
            return ()

    def _safe_qa_reports(self, mission_id: str) -> tuple[QAReport, ...]:
        try:
            return self.get_qa_reports(mission_id)
        except MissionArtifactError:
            return ()

    def _execution_task_status(
        self,
        *,
        record: MissionRecord,
        execution_report: ExecutionReport | None,
        qa_report: QAReport | None,
    ) -> str:
        if qa_report is not None:
            if qa_report.status == QAStatus.FAIL:
                return "failed"
            if qa_report.status == QAStatus.BLOCKED:
                return "blocked"
        if execution_report is not None:
            if execution_report.status == ExecutionStatus.FAILED:
                return "failed"
            if execution_report.status == ExecutionStatus.BLOCKED:
                return "blocked"
            if execution_report.status == ExecutionStatus.SUCCEEDED:
                if qa_report is None or qa_report.status == QAStatus.PASS:
                    return "completed"
                return "running"
        if record.mission_snapshot.phase.value in {"executing", "governing", "completed"}:
            return "running"
        return "not_started"

    def _overall_execution_status(
        self,
        *,
        total_tasks: int,
        counts: dict[str, int],
    ) -> str:
        if total_tasks == 0:
            return "not_started"
        if counts["failed"] > 0:
            return "failed"
        if counts["blocked"] > 0:
            return "blocked"
        if counts["completed"] == total_tasks:
            return "completed"
        return "running"

    def _execution_summary_text(
        self,
        *,
        total_tasks: int,
        counts: dict[str, int],
    ) -> str:
        if total_tasks == 0:
            return "execution has not started because planning artifacts are not ready yet"
        return (
            f"{counts['completed']}/{total_tasks} tasks completed; "
            f"{counts['running']} running, "
            f"{counts['blocked']} blocked, "
            f"{counts['failed']} failed, "
            f"{counts['not_started']} not started"
        )

    def _configured_executor_kind(self) -> str:
        executor = self._default_executor
        if executor is None:
            return "unconfigured"
        executor_name = executor.__class__.__name__
        if executor_name == "StubExecutor":
            return "stub"
        if isinstance(executor, UnavailableExecutor):
            return "disabled"
        if executor_name == "CommandCodexExecutor":
            return "external_command"
        if executor_name == "CodexCliExecutor":
            return "codex_cli"
        return re.sub(r"(?<!^)(?=[A-Z])", "_", executor_name).lower()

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

    def get_product_execution_mapping(self, mission_id: str) -> ProductExecutionMapping:
        record = self.get_mission(mission_id)
        artifact_id = record.artifact_refs.product_execution_mapping_id
        if artifact_id:
            try:
                return ProductExecutionMapping.model_validate(
                    self._get_artifact_content(artifact_id)
                )
            except MissionArtifactError:
                pass
        return self._planning_service.build_product_execution_mapping(
            architecture_document=self.get_architecture_document(mission_id),
            product_document_ref=record.artifact_refs.product_document_id,
            architecture_document_ref=record.artifact_refs.architecture_document_id,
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
        return self._get_gate_markdown_variant(mission_id, gate, audit=False)

    def get_gate_markdown_audit(self, mission_id: str, gate: GateName) -> str:
        return self._get_gate_markdown_variant(mission_id, gate, audit=True)

    def _get_gate_markdown_variant(
        self,
        mission_id: str,
        gate: GateName,
        *,
        audit: bool,
    ) -> str:
        record = self.get_mission(mission_id)
        if gate == GateName.GATE_A:
            artifact_id = (
                record.artifact_refs.gate_a_markdown_audit_id
                if audit
                else record.artifact_refs.gate_a_markdown_id
            )
        elif gate == GateName.GATE_B:
            artifact_id = (
                record.artifact_refs.gate_b_markdown_audit_id
                if audit
                else record.artifact_refs.gate_b_markdown_id
            )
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
        gate_c_artifact_refs = self._gate_review_artifact_refs(
            GateName.GATE_C,
            record.artifact_refs,
        )
        self._emit_approval_resolved(
            mission_id,
            gate=GateName.GATE_C,
            action=action,
            summary="Gate C proposal decision recorded.",
            artifact_refs=gate_c_artifact_refs,
            next_action="watch_remaining_gate_c_proposals",
            phase=mission.phase.value,
            payload={
                "proposal_id": proposal_id,
                "comments": comments,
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
        if not pending_proposals:
            upward_review_artifact_refs = self._signal_artifact_refs(
                updated.artifact_refs.goal_brief_id,
                updated.artifact_refs.module_delivery_bundle_ids,
                updated.artifact_refs.repository_qa_report_id,
            )
            self._emit_artifact_ready(
                mission_id,
                artifact_kind="upward_review_chain",
                summary="Upward review chain is complete after Gate C decisions.",
                artifact_refs=upward_review_artifact_refs,
                next_action="inspect_acceptance_summary",
                inspect_target="upward-review-chain",
                api_path=f"/api/v1/missions/{mission_id}/upward-review-chain",
                phase=mission.phase.value,
            )
            self._emit_stage_completed(
                mission_id,
                stage_id="upward_review",
                stage_kind="validation",
                summary="Upward review completed after Gate C decisions.",
                artifact_refs=upward_review_artifact_refs,
                next_action="inspect_acceptance_summary",
                inspect_target="upward-review-chain",
                api_path=f"/api/v1/missions/{mission_id}/upward-review-chain",
                phase=mission.phase.value,
            )
            self._emit_mission_completed(
                mission_id,
                summary="Mission completed after all Gate C proposals were resolved.",
                artifact_refs=self._signal_artifact_refs(
                    updated.artifact_refs.goal_brief_id,
                    updated.artifact_refs.module_delivery_bundle_ids,
                    updated.artifact_refs.repository_qa_report_id,
                ),
                next_action="inspect_snapshot_and_delivery",
                phase=mission.phase.value,
            )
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

        def progress_callback(progress: dict[str, str]) -> None:
            role_id = progress.get("role_id", "unknown_role")
            role_name = progress.get("role_name", role_id)
            progress_status = progress.get("status", "started")
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="architecture_convergence",
                stage_kind="convergence",
                role_id=role_id,
                role_name=role_name,
                progress_status=progress_status,
                summary=(
                    f"{role_name} {progress_status} during architecture convergence."
                ),
                next_action="wait_for_gate_b_review_package",
                api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)

        try:
            architecture_bundle = self._architecture_service.build_bundle(
                product_document=product_document,
                mission_brief=brief,
                option_memo=memo,
                modules=planned_modules,
                product_document_ref=existing_record.artifact_refs.product_document_id,
                plan_template=existing_record.planning_template,
                progress_callback=progress_callback,
            )
        except Exception:
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="architecture_convergence",
                stage_kind="convergence",
                role_id="architecture_convergence",
                role_name="Architecture Convergence",
                progress_status="failed",
                summary=(
                    "Architecture convergence failed before the Gate B review package "
                    "was ready."
                ),
                next_action="inspect_failure_reason",
                api_path=f"/api/v1/missions/{mission.mission_id}/timeline",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)
            raise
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
        product_execution_mapping = self._planning_service.build_product_execution_mapping(
            architecture_document=architecture_bundle.architecture_document,
            product_document_ref=existing_record.artifact_refs.product_document_id,
            architecture_document_ref=architecture_document_id,
        )
        product_execution_mapping_id = f"product_execution_mapping:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=product_execution_mapping_id,
            model=product_execution_mapping,
            produced_by="planning_service",
        )
        goal_brief_preview = self._build_goal_brief_from_approved_docs(
            brief=brief,
            product_document=product_document,
            architecture_document=architecture_bundle.architecture_document,
            product_execution_mapping=product_execution_mapping,
            product_execution_mapping_ref=product_execution_mapping_id,
        )
        gate_b_checklist = self._build_gate_b_checklist(
            mission_id=mission.mission_id,
            product_document=product_document,
            architecture_document=architecture_bundle.architecture_document,
            product_execution_mapping=product_execution_mapping,
            brief=brief,
            option_memo=memo,
            goal_brief_preview=goal_brief_preview,
            cards=architecture_bundle.cards,
        )
        gate_b_markdown_id = f"gate_b_review_markdown:{mission.mission_id}"
        mission = self._store_gate_markdown(
            mission,
            artifact_id=gate_b_markdown_id,
            audit_artifact_id=f"gate_b_review_markdown_audit:{mission.mission_id}",
            gate=GateName.GATE_B,
            markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=architecture_bundle.oss_leverage_memo,
                architecture_document=architecture_bundle.architecture_document,
                product_execution_mapping=product_execution_mapping,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=architecture_bundle.cards,
                gate_b_checklist=gate_b_checklist,
                include_role_prompts=False,
            ),
            audit_markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=architecture_bundle.oss_leverage_memo,
                architecture_document=architecture_bundle.architecture_document,
                product_execution_mapping=product_execution_mapping,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=architecture_bundle.cards,
                gate_b_checklist=gate_b_checklist,
                include_role_prompts=True,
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
                        "product_execution_mapping_id": product_execution_mapping_id,
                        "architecture_viewpoint_cards_id": architecture_cards_id,
                        "oss_leverage_memo_id": oss_leverage_memo_id,
                        "gate_b_markdown_id": gate_b_markdown_id,
                        "gate_b_markdown_audit_id": (
                            f"gate_b_review_markdown_audit:{mission.mission_id}"
                        ),
                    }
                ),
            }
        )
        gate_b_artifact_refs = self._gate_review_artifact_refs(
            GateName.GATE_B,
            record.artifact_refs,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="gate_b_review_package",
            summary="Gate B review package is ready.",
            artifact_refs=gate_b_artifact_refs,
            next_action="review_gate_b",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
            payload={"gate_id": GateName.GATE_B.value},
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="architecture_convergence",
            stage_kind="convergence",
            summary="Architecture convergence completed and Gate B review package is ready.",
            artifact_refs=gate_b_artifact_refs,
            next_action="review_gate_b",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
        )
        self._emit_approval_requested(
            mission.mission_id,
            gate=GateName.GATE_B,
            summary="Gate B is waiting for human approval.",
            artifact_refs=gate_b_artifact_refs,
            next_action="approve_revise_or_reject_gate_b",
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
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
        regenerated_bundle = self._ground_decision_bundle_modules(
            bundle=regenerated_bundle,
            raw_request=mission.raw_request,
            requested_modules=requested_modules,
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
            audit_artifact_id=self._decision_revision_artifact_id(
                "gate_a_review_markdown_audit",
                mission.mission_id,
                revision_iteration,
            ),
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
                include_role_prompts=False,
                include_pending_placeholders=False,
            ),
            audit_markdown=self._render_gate_a_markdown(
                mission_id=mission.mission_id,
                strategic_intent=regenerated_bundle.strategic_intent,
                strategic_cards=regenerated_bundle.strategic_cards,
                product_document=regenerated_bundle.product_document,
                brief=regenerated_bundle.mission_brief,
                cards=regenerated_bundle.cards,
                option_memo=regenerated_bundle.option_memo,
                revision_comments=revision_comments,
                include_role_prompts=True,
                include_pending_placeholders=True,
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
                        "gate_a_markdown_audit_id": self._decision_revision_artifact_id(
                            "gate_a_review_markdown_audit",
                            mission.mission_id,
                            revision_iteration,
                        ),
                    }
                ),
            }
        )
        gate_a_artifact_refs = self._gate_review_artifact_refs(
            GateName.GATE_A,
            updated_record.artifact_refs,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="gate_a_review_package",
            summary="Gate A review package was regenerated after revision.",
            artifact_refs=gate_a_artifact_refs,
            next_action="review_gate_a",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
            payload={"gate_id": GateName.GATE_A.value},
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="strategy_product_convergence",
            stage_kind="convergence",
            summary="Strategy and product reconvergence completed after Gate A revision.",
            artifact_refs=gate_a_artifact_refs,
            next_action="review_gate_a",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
        )
        self._emit_approval_requested(
            mission.mission_id,
            gate=GateName.GATE_A,
            summary="Gate A is waiting for renewed human approval.",
            artifact_refs=gate_a_artifact_refs,
            next_action="approve_revise_or_reject_gate_a",
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_A.value}",
            phase=mission.phase.value,
            payload={"revision_iteration": revision_iteration},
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
        def progress_callback(progress: dict[str, str]) -> None:
            role_id = progress.get("role_id", "unknown_role")
            role_name = progress.get("role_name", role_id)
            progress_status = progress.get("status", "started")
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="architecture_convergence",
                stage_kind="convergence",
                role_id=role_id,
                role_name=role_name,
                progress_status=progress_status,
                summary=(
                    f"{role_name} {progress_status} during architecture reconvergence."
                ),
                next_action="wait_for_gate_b_review_package",
                api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)

        try:
            regenerated_bundle = self._architecture_service.build_bundle(
                product_document=product_document,
                mission_brief=brief,
                option_memo=memo,
                modules=planned_modules,
                product_document_ref=existing_record.artifact_refs.product_document_id,
                plan_template=existing_record.planning_template,
                revision_comments=revision_comments,
                progress_callback=progress_callback,
            )
        except Exception:
            self._emit_stage_progress(
                mission.mission_id,
                stage_id="architecture_convergence",
                stage_kind="convergence",
                role_id="architecture_convergence",
                role_name="Architecture Convergence",
                progress_status="failed",
                summary=(
                    "Architecture reconvergence failed before the Gate B review package "
                    "was regenerated."
                ),
                next_action="inspect_failure_reason",
                api_path=f"/api/v1/missions/{mission.mission_id}/timeline",
                phase=mission.phase.value,
            )
            self._persist_mission_state(mission.mission_id)
            raise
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
        product_execution_mapping = self._planning_service.build_product_execution_mapping(
            architecture_document=regenerated_bundle.architecture_document,
            product_document_ref=existing_record.artifact_refs.product_document_id,
            architecture_document_ref=architecture_document_artifact_id,
        )
        product_execution_mapping_artifact_id = self._decision_revision_artifact_id(
            "product_execution_mapping",
            mission.mission_id,
            revision_iteration,
        )
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=product_execution_mapping_artifact_id,
            model=product_execution_mapping,
            produced_by="planning_service",
        )
        goal_brief_preview = self._build_goal_brief_from_approved_docs(
            brief=brief,
            product_document=product_document,
            architecture_document=regenerated_bundle.architecture_document,
            product_execution_mapping=product_execution_mapping,
            product_execution_mapping_ref=product_execution_mapping_artifact_id,
        )
        gate_b_checklist = self._build_gate_b_checklist(
            mission_id=mission.mission_id,
            product_document=product_document,
            architecture_document=regenerated_bundle.architecture_document,
            product_execution_mapping=product_execution_mapping,
            brief=brief,
            option_memo=memo,
            goal_brief_preview=goal_brief_preview,
            cards=regenerated_bundle.cards,
        )
        mission = self._store_gate_markdown(
            mission,
            artifact_id=markdown_artifact_id,
            audit_artifact_id=self._decision_revision_artifact_id(
                "gate_b_review_markdown_audit",
                mission.mission_id,
                revision_iteration,
            ),
            gate=GateName.GATE_B,
            markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=regenerated_bundle.oss_leverage_memo,
                architecture_document=regenerated_bundle.architecture_document,
                product_execution_mapping=product_execution_mapping,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=regenerated_bundle.cards,
                gate_b_checklist=gate_b_checklist,
                include_role_prompts=False,
            ),
            audit_markdown=self._render_gate_b_markdown(
                mission_id=mission.mission_id,
                product_document=product_document,
                oss_leverage_memo=regenerated_bundle.oss_leverage_memo,
                architecture_document=regenerated_bundle.architecture_document,
                product_execution_mapping=product_execution_mapping,
                brief=brief,
                option_memo=memo,
                goal_brief_preview=goal_brief_preview,
                cards=regenerated_bundle.cards,
                gate_b_checklist=gate_b_checklist,
                include_role_prompts=True,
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
                        "product_execution_mapping_id": product_execution_mapping_artifact_id,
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
                        "gate_b_markdown_audit_id": self._decision_revision_artifact_id(
                            "gate_b_review_markdown_audit",
                            mission.mission_id,
                            revision_iteration,
                        ),
                    }
                ),
            }
        )
        gate_b_artifact_refs = self._gate_review_artifact_refs(
            GateName.GATE_B,
            updated_record.artifact_refs,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="gate_b_review_package",
            summary="Gate B review package was regenerated after revision.",
            artifact_refs=gate_b_artifact_refs,
            next_action="review_gate_b",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
            payload={"gate_id": GateName.GATE_B.value},
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="architecture_convergence",
            stage_kind="convergence",
            summary="Architecture reconvergence completed after Gate B revision.",
            artifact_refs=gate_b_artifact_refs,
            next_action="review_gate_b",
            requires_human=True,
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
        )
        self._emit_approval_requested(
            mission.mission_id,
            gate=GateName.GATE_B,
            summary="Gate B is waiting for renewed human approval.",
            artifact_refs=gate_b_artifact_refs,
            next_action="approve_revise_or_reject_gate_b",
            inspect_target="gate-package",
            api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_B.value}",
            phase=mission.phase.value,
            payload={"revision_iteration": revision_iteration},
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

    @staticmethod
    def _dedupe_text_items(values: tuple[str, ...]) -> tuple[str, ...]:
        seen: set[str] = set()
        ordered: list[str] = []
        for value in values:
            normalized = re.sub(r"\s+", " ", value.strip())
            if not normalized:
                continue
            key = normalized.lower()
            if key in seen:
                continue
            seen.add(key)
            ordered.append(normalized)
        return tuple(ordered)

    def _build_goal_brief_from_approved_docs(
        self,
        *,
        brief: MissionBrief,
        product_document: ProductDocument,
        architecture_document: ArchitectureDocument,
        product_execution_mapping: ProductExecutionMapping,
        product_execution_mapping_ref: str | None = None,
    ) -> GoalBrief:
        risk_boundaries = self._dedupe_text_items(
            (
                *brief.risk_boundaries,
                *product_document.key_risks,
                *architecture_document.review_risks,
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
            self._build_gate_b_mapping_lines(product_execution_mapping)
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
            product_execution_mapping=self.get_product_execution_mapping(mission.mission_id),
            product_execution_mapping_ref=existing_record.artifact_refs.product_execution_mapping_id,
        )
        goal_brief_id = f"goal_brief:{mission.mission_id}"
        mission = self._store_artifact_with_id(
            mission,
            artifact_id=goal_brief_id,
            model=goal_brief,
            produced_by="goal_brief_compiler",
        )
        goal_brief_refs = self._signal_artifact_refs(
            goal_brief_id,
            existing_record.artifact_refs.product_execution_mapping_id,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="goal_brief",
            summary="Goal Brief is ready after Gate B approval.",
            artifact_refs=goal_brief_refs,
            next_action="inspect_goal_brief",
            inspect_target="goal-brief",
            api_path=f"/api/v1/missions/{mission.mission_id}/goal-brief",
            phase=mission.phase.value,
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
            product_execution_mapping_ref=existing_record.artifact_refs.product_execution_mapping_id,
            plan_template=existing_record.planning_template,
        )
        planning_artifact_refs = self._signal_artifact_refs(
            goal_brief_id,
            planned.task_tree_artifact_id,
            planned.task_contract_ids,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="planning_contract_bundle",
            summary="Task tree and task contracts are ready for execution.",
            artifact_refs=planning_artifact_refs,
            next_action="inspect_task_contracts",
            inspect_target="task-contracts",
            api_path=f"/api/v1/missions/{mission.mission_id}/task-contracts",
            phase=mission.phase.value,
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="planning_contracts_ready",
            stage_kind="planning",
            summary="Planning completed and execution contracts are ready.",
            artifact_refs=planning_artifact_refs,
            next_action="watch_execution_delivery",
            inspect_target="task-contracts",
            api_path=f"/api/v1/missions/{mission.mission_id}/task-contracts",
            phase=mission.phase.value,
        )
        self._emit_stage_started(
            mission.mission_id,
            stage_id="execution_delivery",
            stage_kind="execution",
            summary="Execution delivery has started.",
            artifact_refs=planning_artifact_refs,
            next_action="watch_execution_delivery",
            inspect_target="module-delivery-bundles",
            api_path=(
                f"/api/v1/missions/{mission.mission_id}/module-delivery-bundles"
            ),
            phase=mission.phase.value,
        )
        planning_checkpoint_record = existing_record.model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(planned.mission),
                "planning_modules": planned_modules,
                "acceptance_summary": AcceptanceSummary(
                    accepted=False,
                    notes=(
                        "goal brief and execution contracts are persisted",
                        "execution delivery is in progress",
                    ),
                ),
                "artifact_refs": existing_record.artifact_refs.model_copy(
                    update={
                        "goal_brief_id": goal_brief_id,
                        "task_tree_id": planned.task_tree_artifact_id,
                        "task_contract_ids": planned.task_contract_ids,
                    }
                ),
            }
        )
        self._missions[mission.mission_id] = planned.mission
        self._records[mission.mission_id] = planning_checkpoint_record
        self._persist_mission_state(mission.mission_id)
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
        execution_artifact_refs = self._signal_artifact_refs(
            workflow_summary.execution_report_ids,
            workflow_summary.qa_report_ids,
            workflow_summary.branch_acceptance_report_ids,
            workflow_summary.module_delivery_bundle_ids,
            workflow_summary.repository_qa_report_id,
        )
        self._emit_artifact_ready(
            mission.mission_id,
            artifact_kind="execution_delivery_bundle",
            summary="Execution reports, QA evidence, and module delivery bundles are ready.",
            artifact_refs=execution_artifact_refs,
            next_action=(
                "inspect_upward_review_chain"
                if workflow_summary.ready_for_gate_b
                else "inspect_module_delivery_bundles"
            ),
            requires_human=not workflow_summary.ready_for_gate_b,
            inspect_target="module-delivery-bundles",
            api_path=(
                f"/api/v1/missions/{mission.mission_id}/module-delivery-bundles"
            ),
            phase=mission.phase.value,
        )
        self._emit_stage_completed(
            mission.mission_id,
            stage_id="execution_delivery",
            stage_kind="execution",
            summary=(
                "Execution delivery finished and upward review can proceed."
                if workflow_summary.ready_for_gate_b
                else "Execution delivery finished with blocked items that need review."
            ),
            artifact_refs=execution_artifact_refs,
            next_action=(
                "inspect_upward_review_chain"
                if workflow_summary.ready_for_gate_b
                else "inspect_module_delivery_bundles"
            ),
            requires_human=not workflow_summary.ready_for_gate_b,
            inspect_target=(
                "upward-review-chain"
                if workflow_summary.ready_for_gate_b
                else "module-delivery-bundles"
            ),
            api_path=(
                f"/api/v1/missions/{mission.mission_id}/upward-review-chain"
                if workflow_summary.ready_for_gate_b
                else f"/api/v1/missions/{mission.mission_id}/module-delivery-bundles"
            ),
            phase=mission.phase.value,
        )
        self._records[mission.mission_id] = updated_record
        self._persist_mission_state(mission.mission_id)

        if not workflow_summary.ready_for_gate_b:
            return updated_record.model_copy(deep=True)
        self._emit_stage_started(
            mission.mission_id,
            stage_id="upward_review",
            stage_kind="validation",
            summary="Upward review has started.",
            artifact_refs=execution_artifact_refs,
            next_action="watch_governance_review",
            inspect_target="upward-review-chain",
            api_path=f"/api/v1/missions/{mission.mission_id}/upward-review-chain",
            phase=mission.phase.value,
        )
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
        upward_review_artifact_refs = self._signal_artifact_refs(
            current_record.artifact_refs.goal_brief_id,
            current_record.artifact_refs.module_delivery_bundle_ids,
            current_record.artifact_refs.repository_qa_report_id,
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
            gate_c_artifact_refs = self._gate_review_artifact_refs(
                GateName.GATE_C,
                current_record.artifact_refs,
            )
            self._emit_artifact_ready(
                mission.mission_id,
                artifact_kind="upward_review_chain",
                summary="Upward review chain is ready for inspection.",
                artifact_refs=upward_review_artifact_refs,
                next_action="inspect_upward_review_chain",
                inspect_target="upward-review-chain",
                api_path=f"/api/v1/missions/{mission.mission_id}/upward-review-chain",
                phase=mission.phase.value,
            )
            self._emit_artifact_ready(
                mission.mission_id,
                artifact_kind="gate_c_review_package",
                summary="Gate C review package is ready.",
                artifact_refs=gate_c_artifact_refs,
                next_action="review_gate_c",
                requires_human=True,
                inspect_target="gate-package",
                api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_C.value}",
                phase=mission.phase.value,
                payload={"gate_id": GateName.GATE_C.value},
            )
            self._emit_approval_requested(
                mission.mission_id,
                gate=GateName.GATE_C,
                summary="Gate C is waiting for human governance approval.",
                artifact_refs=gate_c_artifact_refs,
                next_action="approve_or_reject_gate_c_proposals",
                inspect_target="gate-package",
                api_path=f"/api/v1/missions/{mission.mission_id}/gates/{GateName.GATE_C.value}",
                phase=mission.phase.value,
            )
        else:
            mission = self._mission_service.close_governance(mission)
            self._record_phase_changed(mission, previous_phase=previous_phase)
            self._emit_artifact_ready(
                mission.mission_id,
                artifact_kind="upward_review_chain",
                summary="Upward review chain is complete.",
                artifact_refs=upward_review_artifact_refs,
                next_action="inspect_acceptance_summary",
                inspect_target="upward-review-chain",
                api_path=f"/api/v1/missions/{mission.mission_id}/upward-review-chain",
                phase=mission.phase.value,
            )
            self._emit_stage_completed(
                mission.mission_id,
                stage_id="upward_review",
                stage_kind="validation",
                summary="Upward review completed with no pending governance proposals.",
                artifact_refs=upward_review_artifact_refs,
                next_action="inspect_acceptance_summary",
                inspect_target="upward-review-chain",
                api_path=f"/api/v1/missions/{mission.mission_id}/upward-review-chain",
                phase=mission.phase.value,
            )
        self._missions[mission.mission_id] = mission

        record = self.get_mission(mission.mission_id).model_copy(
            update={
                "mission_snapshot": self._mission_service.snapshot(mission),
                "governance_summary": governance_summary,
            }
        )
        self._records[mission.mission_id] = record
        self._persist_mission_state(mission.mission_id)
        if not governance_summary.proposals:
            self._emit_mission_completed(
                mission.mission_id,
                summary="Mission completed and governance closed.",
                artifact_refs=self._signal_artifact_refs(
                    record.artifact_refs.goal_brief_id,
                    record.artifact_refs.module_delivery_bundle_ids,
                    record.artifact_refs.repository_qa_report_id,
                ),
                next_action="inspect_snapshot_and_delivery",
                phase=mission.phase.value,
            )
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
        audit_artifact_id: str | None = None,
        gate: GateName,
        markdown: str,
        audit_markdown: str | None = None,
    ) -> Mission:
        doc_path = self._write_markdown_doc(
            mission_id=mission.mission_id,
            artifact_id=artifact_id,
            markdown=markdown,
        )
        if audit_artifact_id is not None and audit_markdown is not None:
            audit_doc_path = self._write_markdown_doc(
                mission_id=mission.mission_id,
                artifact_id=audit_artifact_id,
                markdown=audit_markdown,
            )
            self._artifact_store.put(
                ArtifactEnvelope(
                    artifact_id=audit_artifact_id,
                    artifact_type="generic",
                    produced_by="missions",
                    content={
                        "gate": gate.value,
                        "format": "markdown",
                        "view": "audit",
                        "markdown": audit_markdown,
                        "doc_path": audit_doc_path,
                    },
                )
            )
            mission = self._mission_service.attach_artifact(mission, audit_artifact_id)
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type="generic",
                produced_by="missions",
                content={
                    "gate": gate.value,
                    "format": "markdown",
                    "view": "human",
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
        return self._render_goal_brief_section_with_options(
            goal_brief,
            include_pending_placeholders=True,
        )

    def _render_goal_brief_section_with_options(
        self,
        goal_brief: GoalBrief,
        *,
        include_pending_placeholders: bool,
    ) -> list[str]:
        lines = [
            "## Goal Brief",
            f"- Goal: {goal_brief.goal}",
            "- In scope:",
        ]
        if goal_brief.in_scope:
            lines.extend(f"  - {item}" for item in goal_brief.in_scope)
        else:
            lines.append("  - No in-scope items were recorded.")
        lines.append("- Out of scope:")
        if goal_brief.out_of_scope:
            lines.extend(f"  - {item}" for item in goal_brief.out_of_scope)
        else:
            lines.append("  - No out-of-scope items were recorded.")
        lines.append("- Acceptance criteria:")
        if goal_brief.acceptance_criteria:
            lines.extend(f"  - {item}" for item in goal_brief.acceptance_criteria)
        else:
            lines.append("  - No acceptance criteria were recorded.")
        lines.append("- Risk boundaries:")
        if goal_brief.risk_boundaries:
            lines.extend(f"  - {item}" for item in goal_brief.risk_boundaries)
        else:
            lines.append("  - No execution risk boundaries were recorded.")
        if goal_brief.approved_product_modules or include_pending_placeholders:
            lines.append("- Approved product modules:")
        if goal_brief.approved_product_modules:
            lines.extend(f"  - {item}" for item in goal_brief.approved_product_modules)
        elif include_pending_placeholders:
            lines.append("  - No approved product modules are available yet.")
        if goal_brief.execution_modules or include_pending_placeholders:
            lines.append("- Execution modules:")
        if goal_brief.execution_modules:
            lines.extend(f"  - {item}" for item in goal_brief.execution_modules)
        elif include_pending_placeholders:
            lines.append("  - No execution modules are available yet.")
        if goal_brief.module_traceability or include_pending_placeholders:
            lines.append("- Module traceability:")
        if goal_brief.module_traceability:
            lines.extend(f"  - {item}" for item in goal_brief.module_traceability)
        elif include_pending_placeholders:
            lines.append("  - No product-to-execution traceability is available yet.")
        if goal_brief.product_execution_mapping_ref or include_pending_placeholders:
            lines.append(
                "- Product execution mapping ref: "
                + (goal_brief.product_execution_mapping_ref or "not generated yet")
            )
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
                else "- Modules: no recommended modules were recorded."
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
            lines.append("- No viewpoint summaries were recorded.")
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
                else "- Approved product modules: no approved product modules were recorded."
            ),
            (
                "- Execution modules: "
                + ", ".join(architecture_document.recommended_modules)
                if architecture_document.recommended_modules
                else "- Execution modules: no execution modules were recorded."
            ),
            f"- Decision rationale: {architecture_document.decision_rationale}",
        ]
        termination_contract = architecture_document.termination_contract
        if termination_contract is not None:
            lines.extend(
                (
                    f"- Canonical termination contract: {termination_contract.contract_name}",
                    "- Termination kinds: "
                    + ", ".join(kind.value for kind in termination_contract.terminal_kinds),
                    "- Polling policy: " + termination_contract.polling_policy,
                )
            )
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
        if termination_contract is not None:
            self._append_named_item_section(
                lines,
                title="Unified Termination Contract",
                items=(
                    f"Summary: {termination_contract.summary}",
                    f"Kind relationship: {termination_contract.kind_relationship}",
                    "Canonical fields: "
                    + ", ".join(termination_contract.canonical_fields),
                    "Polling policy: " + termination_contract.polling_policy,
                    "Evidence policy: " + termination_contract.evidence_policy,
                )
                + tuple(
                    (
                        f"Observation[{observation.surface}]: {observation.direct_fact} | "
                        "kinds="
                        + ", ".join(
                            kind.value for kind in observation.supported_kinds
                        )
                        + " | "
                        + f"source_ref={observation.source_ref} | "
                        + f"evidence_ref={observation.evidence_ref}"
                    )
                    for observation in termination_contract.observations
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
        empty_message: str = "No items were recorded.",
    ) -> None:
        lines.extend(["", f"## {title}"])
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append(f"- {empty_message}")

    @staticmethod
    def _append_named_item_section(
        lines: list[str],
        *,
        title: str,
        items: tuple[str, ...],
        empty_message: str = "No items were recorded.",
    ) -> None:
        lines.append(f"### {title}")
        if items:
            lines.extend(f"- {item}" for item in items)
        else:
            lines.append(f"- {empty_message}")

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
                lines.append("- No items were recorded.")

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
        include_role_prompts: bool,
        include_pending_placeholders: bool,
    ) -> str:
        goal_brief = brief.as_goal_brief()
        lines = [f"# Gate A Review - {mission_id}", ""]
        lines.extend(self._render_product_document_section(product_document))
        lines.append("")
        lines.extend(
            self._render_goal_brief_section_with_options(
                goal_brief,
                include_pending_placeholders=include_pending_placeholders,
            )
        )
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
                items=strategic_intent.success_criteria,
                empty_message="No strategic success criteria were recorded.",
            )
            self._append_named_item_section(
                lines,
                title="Non-goals",
                items=strategic_intent.non_goals,
                empty_message="No strategic non-goals were recorded.",
            )
            self._append_named_item_section(
                lines,
                title="Hard Constraints",
                items=strategic_intent.hard_constraints,
                empty_message="No strategic hard constraints were recorded.",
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
            lines.append(f"### {role_label}")
            if include_role_prompts:
                system_prompt = self._decision_service.get_strategic_system_prompt(
                    card.role.value
                )
                lines.extend(
                    [
                        "#### Role System Prompt",
                        "```text",
                        system_prompt,
                        "```",
                        "",
                    ]
                )
            lines.append("#### Role Response")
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
        for product_card in cards:
            role_label = product_card.role.display_name
            lines.append(f"### {role_label}")
            if include_role_prompts:
                system_prompt = self._decision_service.get_system_prompt(
                    product_card.role.value
                )
                lines.extend(
                    [
                        "#### Role System Prompt",
                        "```text",
                        system_prompt,
                        "```",
                        "",
                    ]
                )
            lines.append("#### Role Response")
            if product_card.response_markdown and product_card.response_markdown.strip():
                lines.append(product_card.response_markdown.strip())
            else:
                lines.extend(
                    [
                        f"- Summary: {product_card.summary}",
                        f"- Position: {product_card.position or product_card.summary}",
                        f"- Proposal: {product_card.proposal or product_card.recommendation}",
                        (
                            "- Critical analysis: "
                            + (product_card.critical_analysis or "none")
                        ),
                        (
                            "- Convergence advice: "
                            + (product_card.convergence_advice or "none")
                        ),
                    ]
                )
                if product_card.implementation_path:
                    lines.append("- Implementation path:")
                    lines.extend(f"  - {step}" for step in product_card.implementation_path)
                evidence = tuple(item for item in product_card.evidence if item)
                if evidence:
                    lines.append("- Evidence:")
                    lines.extend(f"  - {item}" for item in evidence)
                risks = tuple(item for item in product_card.risks if item)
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
        product_execution_mapping: ProductExecutionMapping,
        brief: MissionBrief,
        option_memo: OptionMemo,
        goal_brief_preview: GoalBrief,
        cards: tuple[ArchitectureViewpointCard, ...],
        gate_b_checklist: GateBChecklist,
        include_role_prompts: bool,
    ) -> str:
        approved_product_modules = product_execution_mapping.approved_product_modules
        execution_modules = product_execution_mapping.execution_modules
        mapping_lines = self._build_gate_b_mapping_lines(product_execution_mapping)
        unmapped_execution_modules = self._gate_b_unmapped_execution_modules(
            product_execution_mapping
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
                items=oss_leverage_memo.candidate_components,
                empty_message="No candidate components were recorded.",
            )
            self._append_named_item_section(
                lines,
                title="License Risks",
                items=oss_leverage_memo.license_risks,
                empty_message="No OSS license risks were recorded.",
            )
            self._append_named_item_section(
                lines,
                title="Maturity Risks",
                items=oss_leverage_memo.maturity_risks,
                empty_message="No OSS maturity risks were recorded.",
            )
            self._append_named_item_section(
                lines,
                title="Extensibility Notes",
                items=oss_leverage_memo.extensibility_notes,
                empty_message="No OSS extensibility notes were recorded.",
            )
            lines.append("")
        lines.extend(
            self._render_goal_brief_section_with_options(
                goal_brief_preview,
                include_pending_placeholders=include_role_prompts,
            )
        )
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
                (
                    "Mapped execution modules: "
                    f"{len(execution_modules) - len(unmapped_execution_modules)}/"
                    f"{len(execution_modules)}"
                ),
                "Uncovered approved product modules: "
                + (
                    ", ".join(product_execution_mapping.uncovered_product_modules)
                    if product_execution_mapping.uncovered_product_modules
                    else "none"
                ),
                "Canonical termination contract: "
                + (
                    architecture_document.termination_contract.contract_name
                    if architecture_document.termination_contract is not None
                    else "none"
                ),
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
                f"Traceability summary: {product_execution_mapping.summary}",
                (
                    "Termination kinds: "
                    + ", ".join(
                        kind.value
                        for kind in architecture_document.termination_contract.terminal_kinds
                    )
                    if architecture_document.termination_contract is not None
                    else "Termination kinds: none"
                ),
                f"Mission acceptance targets: {len(brief.acceptance_criteria)}",
                checklist_summary,
            ),
        )
        risks = list(
            self._dedupe_text_items(
                tuple(item.risk for item in gate_b_checklist.risk_assessment)
            )
        )
        failing_docs = [
            item.item
            for item in gate_b_checklist.documentation_check
            if item.status != DocumentationStatus.PASS
        ]
        if failing_docs:
            risks.append("Documentation gaps remain in: " + ", ".join(failing_docs))
        if blockers:
            risks.append("Blocking checklist items remain in: " + ", ".join(blockers))
        if unmapped_execution_modules:
            risks.append(
                "execution modules without explicit product mapping: "
                + ", ".join(unmapped_execution_modules)
            )
        if product_execution_mapping.uncovered_product_modules:
            risks.append(
                "approved product modules not yet covered by execution mapping: "
                + ", ".join(product_execution_mapping.uncovered_product_modules)
            )
        risks = list(self._dedupe_text_items(tuple(risks)))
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
        self._append_named_item_section(
            lines,
            title="Product To Execution Mapping",
            items=mapping_lines or ("No product-to-execution mapping evidence was generated.",),
        )
        lines.extend(["### Architecture Roles"])
        for card in cards:
            lines.append(f"#### {card.role.value}")
            if include_role_prompts:
                lines.extend(
                    [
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
            product_execution_mapping = self.get_product_execution_mapping(mission_id)
            brief = self.get_brief(mission_id)
            option_memo = self.get_option_memo(mission_id)
            cards = self.get_architecture_cards(mission_id)
            goal_brief_preview = self._build_goal_brief_from_approved_docs(
                brief=brief,
                product_document=product_document,
                architecture_document=architecture_document,
                product_execution_mapping=product_execution_mapping,
                product_execution_mapping_ref=(
                    self.get_mission(mission_id).artifact_refs.product_execution_mapping_id
                ),
            )
            gate_b_checklist = self._build_gate_b_checklist(
                mission_id=mission_id,
                product_document=product_document,
                architecture_document=architecture_document,
                product_execution_mapping=product_execution_mapping,
                brief=brief,
                option_memo=option_memo,
                goal_brief_preview=goal_brief_preview,
                cards=cards,
            )
            return GateBReviewPackage(
                product_document=product_document,
                oss_leverage_memo=self.get_oss_leverage_memo(mission_id),
                architecture_document=architecture_document,
                product_execution_mapping=product_execution_mapping,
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
        product_execution_mapping: ProductExecutionMapping,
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
                product_execution_mapping=product_execution_mapping,
                goal_brief_preview=goal_brief_preview,
                option_memo=option_memo,
            ),
            requirement_coverage=self._build_gate_b_requirement_coverage_items(
                product_document=product_document,
                architecture_document=architecture_document,
                product_execution_mapping=product_execution_mapping,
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

    def _build_gate_b_mapping_lines(
        self,
        product_execution_mapping: ProductExecutionMapping,
    ) -> tuple[str, ...]:
        return tuple(
            (
                f"{entry.execution_module} -> "
                f"{', '.join(entry.product_scope_refs) if entry.product_scope_refs else 'none'} "
                f"[{entry.status.value}] | {entry.rationale}"
            )
            for entry in product_execution_mapping.entries
        )

    def _gate_b_unmapped_execution_modules(
        self,
        product_execution_mapping: ProductExecutionMapping,
    ) -> tuple[str, ...]:
        return tuple(
            entry.execution_module
            for entry in product_execution_mapping.entries
            if not entry.product_scope_refs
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
        product_execution_mapping: ProductExecutionMapping,
        goal_brief_preview: GoalBrief,
        option_memo: OptionMemo,
    ) -> tuple[GoalAlignmentItem, ...]:
        product_modules = tuple(
            dict.fromkeys(
                module.strip()
                for module in (product_document.recommended_modules or option_memo.modules)
                if module.strip()
            )
        )
        approved_product_modules = product_execution_mapping.approved_product_modules
        execution_modules = product_execution_mapping.execution_modules
        scope_mismatch = tuple(
            sorted(set(product_modules).symmetric_difference(set(approved_product_modules)))
        )
        unmapped_execution_modules = self._gate_b_unmapped_execution_modules(
            product_execution_mapping
        )
        module_status = (
            CoverageStatus.COVERED
            if approved_product_modules
            and not scope_mismatch
            and not unmapped_execution_modules
            and not product_execution_mapping.uncovered_product_modules
            else CoverageStatus.PARTIAL
        )
        module_evidence: tuple[str, ...] = (
            "product-approved modules: "
            + (", ".join(product_modules) if product_modules else "none"),
            "architecture scope anchors: "
            + (", ".join(approved_product_modules) if approved_product_modules else "none"),
            "execution modules: "
            + (", ".join(execution_modules) if execution_modules else "none"),
            "product-to-execution mapping: "
            + (
                " ; ".join(self._build_gate_b_mapping_lines(product_execution_mapping))
                if product_execution_mapping.entries
                else "none"
            ),
        )
        if architecture_document.termination_contract is not None:
            module_evidence += (
                "termination contract: " + architecture_document.termination_contract.contract_name,
                "termination observations: "
                + ", ".join(
                    observation.surface
                    for observation in architecture_document.termination_contract.observations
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
        if product_execution_mapping.uncovered_product_modules:
            module_evidence += (
                "approved product modules not yet covered by execution mapping: "
                + ", ".join(product_execution_mapping.uncovered_product_modules),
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
        product_execution_mapping: ProductExecutionMapping,
        option_memo: OptionMemo,
        brief: MissionBrief,
    ) -> tuple[RequirementCoverageItem, ...]:
        del option_memo
        approved_product_modules = product_execution_mapping.approved_product_modules
        execution_modules = product_execution_mapping.execution_modules
        unmapped_execution_modules = self._gate_b_unmapped_execution_modules(
            product_execution_mapping
        )
        product_modules = tuple(product_document.recommended_modules)
        approved_scope_status = (
            CoverageStatus.COVERED
            if set(product_modules).issubset(set(approved_product_modules))
            else CoverageStatus.PARTIAL
        )
        execution_trace_status = (
            CoverageStatus.COVERED
            if execution_modules
            and not unmapped_execution_modules
            and not product_execution_mapping.uncovered_product_modules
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
                    "traceability summary: " + product_execution_mapping.summary,
                    "product-to-execution mapping: "
                    + (
                        " ; ".join(self._build_gate_b_mapping_lines(product_execution_mapping))
                        or "none"
                    ),
                    "module responsibilities: "
                    + (
                        ", ".join(
                            module.module
                            for module in architecture_document.module_responsibilities
                        )
                        or "none"
                    ),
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
        termination_contract = architecture_document.termination_contract
        if termination_contract is not None:
            observed_surfaces = tuple(
                observation.surface for observation in termination_contract.observations
            )
            termination_status = (
                CoverageStatus.COVERED
                if {"api", "missions", "shell", "observability"}.issubset(set(observed_surfaces))
                and {
                    "completed",
                    "review_completed",
                }
                == {kind.value for kind in termination_contract.terminal_kinds}
                else CoverageStatus.PARTIAL
            )
            items.append(
                RequirementCoverageItem(
                    criterion=(
                        "architecture defines one canonical termination contract across api, "
                        "missions, shell, and observability"
                    ),
                    evidence=(
                        "termination contract: " + termination_contract.contract_name,
                        "terminal kinds: "
                        + ", ".join(kind.value for kind in termination_contract.terminal_kinds),
                        "observed surfaces: " + ", ".join(observed_surfaces),
                        "polling policy: " + termination_contract.polling_policy,
                    ),
                    status=termination_status,
                )
            )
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
            if (
                ("termination" in lowered or "completion" in lowered or "approval" in lowered)
                and termination_contract is not None
            ):
                evidence.append(
                    "termination contract kinds: "
                    + ", ".join(kind.value for kind in termination_contract.terminal_kinds)
                )
                evidence.append(
                    "termination contract observations: "
                    + ", ".join(
                        observation.surface
                        for observation in termination_contract.observations
                    )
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
        items: list[RiskAssessmentItem] = []
        seen: set[str] = set()

        def record(risk: str, *, source: str, severity: RiskSeverity) -> None:
            normalized = re.sub(r"\s+", " ", risk.strip())
            if not normalized:
                return
            key = normalized.lower()
            if key in seen:
                return
            seen.add(key)
            items.append(
                RiskAssessmentItem(
                    risk=normalized,
                    source=source,
                    severity=severity,
                )
            )

        for risk in product_document.key_risks:
            record(
                risk,
                source="product_document.key_risks",
                severity=RiskSeverity.MEDIUM,
            )
        for risk in architecture_document.review_risks:
            record(
                risk,
                source="architecture_document.review_risks",
                severity=RiskSeverity.MEDIUM,
            )
        for card in cards:
            for risk in card.risks:
                record(
                    risk,
                    source=f"architecture_card:{card.role.value}",
                    severity=RiskSeverity.MEDIUM,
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
        integrator_card = next(
            (
                card
                for card in cards
                if card.role == ArchitectureRole.ARCHITECTURE_INTEGRATOR
            ),
            None,
        )
        integrator_ready = self._gate_b_integrator_ready(
            architecture_document=architecture_document,
            integrator_card=integrator_card,
        )
        items = [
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
            DocumentationChecklistItem(
                item="architecture integrator approves the freeze with no blocking items",
                status=(
                    DocumentationStatus.PASS
                    if integrator_ready
                    else DocumentationStatus.FAIL
                ),
            ),
        ]
        if architecture_document.termination_contract is not None:
            items.append(
                DocumentationChecklistItem(
                    item="architecture document declares the canonical termination contract",
                    status=DocumentationStatus.PASS,
                )
            )
        return tuple(items)

    def _gate_b_integrator_ready(
        self,
        *,
        architecture_document: ArchitectureDocument,
        integrator_card: ArchitectureViewpointCard | None,
    ) -> bool:
        if integrator_card is None:
            return False
        blocking_items = self._normalize_integrator_review_items(integrator_card.blocking_items)
        must_fix_before_freeze = self._normalize_integrator_review_items(
            integrator_card.must_fix_before_freeze
        )
        if blocking_items or must_fix_before_freeze:
            return False
        if integrator_card.approval_verdict == ArchitectureApprovalVerdict.APPROVE:
            return True
        approval_sources = (
            architecture_document.approval_recommendation or "",
            architecture_document.decision_rationale or "",
            integrator_card.summary,
            integrator_card.recommendation,
            integrator_card.response_markdown or "",
        )
        approval_text = " ".join(source.lower() for source in approval_sources if source)
        return (
            "approve" in approval_text
            or "approved" in approval_text
            or "ready for approval" in approval_text
        )

    @staticmethod
    def _normalize_integrator_review_items(items: tuple[str, ...]) -> tuple[str, ...]:
        if len(items) != 1:
            return items
        normalized = " ".join(items[0].split()).lower().strip(" .:")
        empty_prefixes = (
            "none",
            "no blockers",
            "no blocking items",
            "no blocking item",
            "no blocking issues",
            "no must fix",
            "no must-fix",
            "no fixes required",
            "nothing to fix",
        )
        if any(
            MissionControlService._matches_empty_review_prefix(normalized, prefix)
            for prefix in empty_prefixes
        ):
            return ()
        return items

    @staticmethod
    def _matches_empty_review_prefix(normalized: str, prefix: str) -> bool:
        return normalized == prefix or normalized.startswith(
            (f"{prefix} ", f"{prefix}.", f"{prefix}:", f"{prefix};")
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
                return (
                    "strategic anchor, product document, and decision evidence are ready "
                    "for product approval"
                )
            return (
                "Gate A packages the strategic anchor, product document, and decision "
                "evidence for review"
            )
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
                    "architecture document, execution mapping, goal brief preview, and "
                    "role evidence are ready for architecture approval"
                )
            return (
                "Gate B packages the architecture document, execution mapping, goal brief "
                "preview, and role evidence for review"
            )
        if mission.current_gate == GateName.GATE_C:
            return "governance proposals are waiting for human rule decisions"
        if status == "decided":
            return "Gate C proposals have already been resolved for this mission"
        return (
            "Gate C packages governance history and proposals "
            "when unresolved risks require review"
        )

    @staticmethod
    def _signal_artifact_refs(*values: object) -> tuple[str, ...]:
        refs: list[str] = []
        for value in values:
            if isinstance(value, str):
                normalized = value.strip()
                if normalized:
                    refs.append(normalized)
                continue
            if isinstance(value, tuple | list):
                for item in value:
                    if isinstance(item, str):
                        normalized = item.strip()
                        if normalized:
                            refs.append(normalized)
        return tuple(dict.fromkeys(refs))

    def _gate_review_artifact_refs(
        self,
        gate: GateName,
        artifact_refs: MissionArtifactRefs,
    ) -> tuple[str, ...]:
        if gate == GateName.GATE_A:
            return self._signal_artifact_refs(
                artifact_refs.strategic_intent_id,
                artifact_refs.strategic_viewpoint_cards_id,
                artifact_refs.mission_brief_id,
                artifact_refs.product_document_id,
                artifact_refs.viewpoint_cards_id,
                artifact_refs.option_memo_id,
                artifact_refs.gate_a_markdown_id,
                artifact_refs.gate_a_markdown_audit_id,
            )
        if gate == GateName.GATE_B:
            return self._signal_artifact_refs(
                artifact_refs.product_document_id,
                artifact_refs.architecture_document_id,
                artifact_refs.product_execution_mapping_id,
                artifact_refs.architecture_viewpoint_cards_id,
                artifact_refs.oss_leverage_memo_id,
                artifact_refs.gate_b_markdown_id,
                artifact_refs.gate_b_markdown_audit_id,
            )
        return self._signal_artifact_refs(
            artifact_refs.goal_brief_id,
            artifact_refs.module_delivery_bundle_ids,
            artifact_refs.repository_qa_report_id,
        )

    def _record_signal_event(
        self,
        mission_id: str,
        event_type: str,
        *,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        requires_human: bool = False,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
        status: str | None = None,
        payload: dict[str, object] | None = None,
    ) -> MissionEvent:
        signal_payload: dict[str, object] = {
            "summary": summary,
            "artifact_refs": artifact_refs,
            "next_action": next_action,
            "requires_human": requires_human,
        }
        if inspect_target is not None:
            signal_payload["inspect_target"] = inspect_target
        if api_path is not None:
            signal_payload["api_path"] = api_path
        if payload:
            signal_payload.update(payload)
        return self._record_event(
            mission_id,
            event_type,
            signal_payload,
            phase=phase,
            status=status,
        )

    def _emit_stage_started(
        self,
        mission_id: str,
        *,
        stage_id: str,
        stage_kind: str,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        requires_human: bool = False,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
    ) -> MissionEvent:
        return self._record_signal_event(
            mission_id,
            "stage:started",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=requires_human,
            inspect_target=inspect_target,
            api_path=api_path,
            phase=phase,
            status="started",
            payload={
                "stage_id": stage_id,
                "stage_kind": stage_kind,
            },
        )

    def _emit_stage_completed(
        self,
        mission_id: str,
        *,
        stage_id: str,
        stage_kind: str,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        requires_human: bool = False,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
    ) -> MissionEvent:
        return self._record_signal_event(
            mission_id,
            "stage:completed",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=requires_human,
            inspect_target=inspect_target,
            api_path=api_path,
            phase=phase,
            status="completed",
            payload={
                "stage_id": stage_id,
                "stage_kind": stage_kind,
            },
        )

    def _emit_stage_progress(
        self,
        mission_id: str,
        *,
        stage_id: str,
        stage_kind: str,
        role_id: str,
        role_name: str,
        progress_status: str,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
    ) -> MissionEvent:
        return self._record_signal_event(
            mission_id,
            "stage:progress",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=False,
            inspect_target=inspect_target,
            api_path=api_path,
            phase=phase,
            status=progress_status,
            payload={
                "stage_id": stage_id,
                "stage_kind": stage_kind,
                "role_id": role_id,
                "role_name": role_name,
                "progress_status": progress_status,
            },
        )

    def _emit_artifact_ready(
        self,
        mission_id: str,
        *,
        artifact_kind: str,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        requires_human: bool = False,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
        payload: dict[str, object] | None = None,
    ) -> MissionEvent:
        extra_payload: dict[str, object] = {"artifact_kind": artifact_kind}
        if payload:
            extra_payload.update(payload)
        return self._record_signal_event(
            mission_id,
            "artifact:ready",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=requires_human,
            inspect_target=inspect_target,
            api_path=api_path,
            phase=phase,
            status="ready",
            payload=extra_payload,
        )

    def _emit_approval_requested(
        self,
        mission_id: str,
        *,
        gate: GateName,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        inspect_target: str | None = None,
        api_path: str | None = None,
        phase: str | None = None,
        payload: dict[str, object] | None = None,
    ) -> MissionEvent:
        extra_payload: dict[str, object] = {"gate_id": gate.value}
        if payload:
            extra_payload.update(payload)
        return self._record_signal_event(
            mission_id,
            "approval:requested",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=True,
            inspect_target=inspect_target,
            api_path=api_path,
            phase=phase,
            status="requested",
            payload=extra_payload,
        )

    def _emit_approval_resolved(
        self,
        mission_id: str,
        *,
        gate: GateName,
        action: GateAction,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        phase: str | None = None,
        payload: dict[str, object] | None = None,
    ) -> MissionEvent:
        extra_payload: dict[str, object] = {
            "gate_id": gate.value,
            "action": action.value,
        }
        if payload:
            extra_payload.update(payload)
        return self._record_signal_event(
            mission_id,
            "approval:resolved",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=False,
            phase=phase,
            status="resolved",
            payload=extra_payload,
        )

    def _emit_mission_completed(
        self,
        mission_id: str,
        *,
        summary: str,
        artifact_refs: tuple[str, ...] = (),
        next_action: str | None = None,
        phase: str | None = None,
    ) -> MissionEvent:
        return self._record_signal_event(
            mission_id,
            "mission:completed",
            summary=summary,
            artifact_refs=artifact_refs,
            next_action=next_action,
            requires_human=False,
            inspect_target="snapshot",
            api_path=f"/api/v1/missions/{mission_id}/snapshot",
            phase=phase,
            status="completed",
        )

    @staticmethod
    def _approval_resolution_signal(
        decision: GateDecision,
    ) -> tuple[str, str | None, str | None]:
        if decision.gate == GateName.GATE_A:
            if decision.action == GateAction.APPROVE:
                return (
                    "Gate A approved; architecture convergence has started.",
                    "watch_architecture_convergence",
                    "architecture_convergence",
                )
            if decision.action == GateAction.REVISE:
                return (
                    "Gate A returned for strategy and product reconvergence.",
                    "wait_for_regenerated_gate_a_review",
                    "strategy_product_convergence",
                )
            return (
                "Gate A rejected; mission stopped before architecture convergence.",
                "inspect_rejection_reason",
                None,
            )
        if decision.gate == GateName.GATE_B:
            if decision.action == GateAction.APPROVE:
                return (
                    "Gate B approved; planning and execution have started.",
                    "watch_execution_delivery",
                    "planning_contracts_ready",
                )
            if decision.action == GateAction.REVISE:
                return (
                    "Gate B returned for architecture reconvergence.",
                    "wait_for_regenerated_gate_b_review",
                    "architecture_convergence",
                )
            return (
                "Gate B rejected; mission stopped before execution.",
                "inspect_rejection_reason",
                None,
            )
        return (
            "Gate C proposal decision recorded.",
            "watch_remaining_gate_c_proposals",
            None,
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
        if entity not in {"mission", "decision", "gate", "governance", "stage"}:
            return
        module = {
            "mission": "missions",
            "decision": "decision",
            "gate": "gates",
            "governance": "governance",
            "stage": "missions",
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
