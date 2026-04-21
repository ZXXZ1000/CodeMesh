from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from codemesh.artifacts import ArtifactEnvelope, ArtifactStore, ArtifactType
from codemesh.execution import (
    CodexExecutor,
    ExecutionError,
    ExecutionReport,
    ExecutionRequest,
    ExecutionService,
    ExecutionStatus,
    RetryDirective,
    WorkspaceLifecycleStatus,
    WorkspaceMergeConflictError,
    build_execution_request,
    cleanup_task_workspace,
    mark_task_workspace,
    merge_task_workspace,
    prepare_task_workspace,
    read_task_workspace_record,
    write_task_patch,
)
from codemesh.missions.models import Mission
from codemesh.missions.scheduler import build_execution_batches
from codemesh.missions.service import MissionService, MissionTransitionError
from codemesh.observability import ObservabilityStore, OperationStatus
from codemesh.planning import (
    ArchitectureDocument,
    MergeConflictPolicy,
    PlanningService,
    PlanTemplate,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskTree,
)
from codemesh.qa import (
    BranchAcceptanceReport,
    CheckResult,
    CheckStatus,
    ModuleDeliveryBundle,
    QAError,
    QAReport,
    QAService,
    QAStatus,
    RepositoryCheckConfig,
    RepositoryQAReport,
)
from codemesh.shared import StrictModel


class MissionWorkflowSummary(StrictModel):
    mission: Mission
    task_tree_artifact_id: str
    task_contract_ids: tuple[str, ...]
    contracts: tuple[TaskContract, ...] = ()
    execution_report_ids: tuple[str, ...] = ()
    qa_report_ids: tuple[str, ...] = ()
    branch_acceptance_report_ids: tuple[str, ...] = ()
    module_delivery_bundle_ids: tuple[str, ...] = ()
    repository_qa_report_id: str | None = None
    repository_qa_status: QAStatus | None = None
    ready_for_gate_b: bool = False


class ContractExecutionOutcome(StrictModel):
    contract: TaskContract
    report: ExecutionReport
    qa_report: QAReport


@dataclass(frozen=True, slots=True)
class PreparedContractExecution:
    contract: TaskContract
    workspace_path: Path
    isolated_workspace_used: bool
    workspace_mode: str | None = None
    target_branch: str | None = None


@dataclass(frozen=True, slots=True)
class WorkerExecutionOutcome:
    prepared: PreparedContractExecution
    report: ExecutionReport


def _coerce_workspace_metadata_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _coerce_workspace_metadata_paths(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item)


class MissionWorkflowService:
    def __init__(
        self,
        *,
        artifact_store: ArtifactStore,
        mission_service: MissionService,
        planning_service: PlanningService,
        execution_service: ExecutionService,
        qa_service: QAService,
        observability_store: ObservabilityStore | None = None,
        codebase_root: str | Path,
        workspace_root: str | Path | None = None,
        patch_root: str | Path | None = None,
        repository_check_config: RepositoryCheckConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._mission_service = mission_service
        self._planning_service = planning_service
        self._execution_service = execution_service
        self._qa_service = qa_service
        self._observability_store = observability_store or ObservabilityStore()
        self._codebase_root = Path(codebase_root).expanduser().resolve()
        self._workspace_root = (
            Path(workspace_root).expanduser().resolve()
            if workspace_root is not None
            else None
        )
        self._patch_root = (
            Path(patch_root).expanduser().resolve()
            if patch_root is not None
            else None
        )
        self._repository_check_config = repository_check_config

    @property
    def codebase_root(self) -> Path:
        return self._codebase_root

    def plan_foundation(
        self,
        mission: Mission,
        *,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        goal: str,
        acceptance_criteria: tuple[str, ...],
        product_document_ref: str | None = None,
        goal_brief_ref: str | None = None,
        architecture_document: ArchitectureDocument | None = None,
        architecture_document_ref: str | None = None,
        product_execution_mapping_ref: str | None = None,
        plan_template: PlanTemplate | str | None = None,
    ) -> MissionWorkflowSummary:
        if mission.phase.value != "planning":
            raise MissionTransitionError(
                "mission must be in planning phase before foundation planning"
            )

        tree, contracts = self._planning_service.build_foundation_plan(
            mission_id=mission.mission_id,
            module=module,
            modules=modules,
            goal=goal,
            acceptance_criteria=acceptance_criteria,
            product_document_ref=product_document_ref,
            goal_brief_ref=goal_brief_ref,
            architecture_document=architecture_document,
            architecture_document_ref=architecture_document_ref,
            product_execution_mapping_ref=product_execution_mapping_ref,
            plan_template=plan_template,
        )
        task_tree_artifact_id = f"{mission.mission_id}:task_tree"
        self._put_artifact(task_tree_artifact_id, "task_tree", tree.model_dump(), "planner")
        updated_mission = self._mission_service.attach_artifact(mission, task_tree_artifact_id)

        contract_ids: list[str] = []
        for contract in contracts:
            artifact_id = f"{mission.mission_id}:task_contract:{contract.task_id}"
            self._put_artifact(artifact_id, "task_contract", contract.model_dump(), "planner")
            updated_mission = self._mission_service.attach_artifact(updated_mission, artifact_id)
            contract_ids.append(artifact_id)

        return MissionWorkflowSummary(
            mission=updated_mission,
            task_tree_artifact_id=task_tree_artifact_id,
            task_contract_ids=tuple(contract_ids),
            contracts=contracts,
        )

    def execute_foundation(
        self,
        mission: Mission,
        *,
        contracts: tuple[TaskContract, ...],
        executor: CodexExecutor,
    ) -> MissionWorkflowSummary:
        if mission.phase.value not in {"planning", "executing"}:
            raise MissionTransitionError("mission must be planning or executing before execution")

        active_mission = (
            self._mission_service.start_execution(mission)
            if mission.phase.value == "planning"
            else mission
        )

        execution_report_ids: list[str] = []
        qa_report_ids: list[str] = []
        branch_acceptance_report_ids: list[str] = []
        module_delivery_bundle_ids: list[str] = []
        repository_qa_report_id: str | None = None
        repository_qa_status: QAStatus | None = None
        ready_for_gate_b = True
        task_tree = TaskTree.model_validate(
            self._artifact_store.get(f"{active_mission.mission_id}:task_tree").artifact.content
        )
        node_map = {node.task_id: node for node in task_tree.nodes}
        contract_ids_by_task_id = {
            contract.task_id: f"{active_mission.mission_id}:task_contract:{contract.task_id}"
            for contract in contracts
        }
        contract_map = {contract.task_id: contract for contract in contracts}
        execution_reports_by_task_id: dict[str, ExecutionReport] = {}
        execution_artifact_ids_by_task_id: dict[str, str] = {}
        qa_reports_by_task_id: dict[str, QAReport] = {}
        qa_artifact_ids_by_task_id: dict[str, str] = {}
        branch_reports_by_task_id: dict[str, BranchAcceptanceReport] = {}
        branch_artifact_ids_by_task_id: dict[str, str] = {}
        module_delivery_bundles_by_branch_id: dict[str, ModuleDeliveryBundle] = {}
        execution_batches = self._build_contract_batches(task_tree, contracts)

        for batch in execution_batches:
            committed_outcomes: list[ContractExecutionOutcome] = []
            prepared_batch: list[PreparedContractExecution] = []

            for contract in batch:
                blocked_dependencies = self._blocked_dependencies(
                    contract,
                    node_map=node_map,
                    qa_reports_by_task_id=qa_reports_by_task_id,
                    branch_reports_by_task_id=branch_reports_by_task_id,
                )
                if blocked_dependencies:
                    committed_outcomes.append(
                        self._build_dependency_blocked_outcome(
                            mission_id=active_mission.mission_id,
                            contract=contract,
                            blocked_dependencies=blocked_dependencies,
                        )
                    )
                    continue
                prepared_batch.append(
                    self._prepare_contract_execution(
                        mission_id=active_mission.mission_id,
                        contract=contract,
                    )
                )

            worker_outcomes = self._execute_prepared_batch(
                mission_id=active_mission.mission_id,
                prepared_batch=tuple(prepared_batch),
                executor=executor,
            )
            committed_outcomes.extend(
                self._commit_worker_outcome(
                    mission_id=active_mission.mission_id,
                    worker_outcome=worker_outcome,
                )
                for worker_outcome in worker_outcomes
            )

            for outcome in sorted(
                committed_outcomes,
                key=lambda item: item.contract.task_id,
            ):
                report = outcome.report
                qa_report = outcome.qa_report
                contract = outcome.contract

                report_artifact_id = (
                    f"{active_mission.mission_id}:execution_report:{contract.task_id}"
                )
                self._put_artifact(
                    report_artifact_id,
                    "execution_report",
                    report.model_dump(),
                    "executor",
                )
                active_mission = self._mission_service.attach_artifact(
                    active_mission,
                    report_artifact_id,
                )
                execution_report_ids.append(report_artifact_id)
                execution_reports_by_task_id[contract.task_id] = report
                execution_artifact_ids_by_task_id[contract.task_id] = report_artifact_id

                qa_artifact_id = f"{active_mission.mission_id}:qa_report:{contract.task_id}"
                self._put_artifact(qa_artifact_id, "qa_report", qa_report.model_dump(), "qa")
                active_mission = self._mission_service.attach_artifact(
                    active_mission,
                    qa_artifact_id,
                )
                qa_report_ids.append(qa_artifact_id)
                qa_reports_by_task_id[contract.task_id] = qa_report
                qa_artifact_ids_by_task_id[contract.task_id] = qa_artifact_id

                if report.status != ExecutionStatus.SUCCEEDED or qa_report.status != QAStatus.PASS:
                    ready_for_gate_b = False

            (
                active_mission,
                batch_branch_artifact_ids,
                batch_branch_reports,
            ) = self._finalize_ready_branches(
                mission=active_mission,
                node_map=node_map,
                qa_reports_by_task_id=qa_reports_by_task_id,
                branch_reports_by_task_id=branch_reports_by_task_id,
            )
            branch_acceptance_report_ids.extend(batch_branch_artifact_ids)
            for branch_task_id, branch_report in batch_branch_reports.items():
                branch_reports_by_task_id[branch_task_id] = branch_report
                branch_artifact_ids_by_task_id[branch_task_id] = (
                    f"{active_mission.mission_id}:branch_acceptance_report:{branch_task_id}"
                )
                if branch_report.status != QAStatus.PASS:
                    ready_for_gate_b = False
            (
                active_mission,
                batch_module_bundle_artifact_ids,
                batch_module_bundles,
            ) = self._finalize_module_delivery_bundles(
                mission=active_mission,
                node_map=node_map,
                contract_map=contract_map,
                contract_ids_by_task_id=contract_ids_by_task_id,
                execution_reports_by_task_id=execution_reports_by_task_id,
                execution_artifact_ids_by_task_id=execution_artifact_ids_by_task_id,
                qa_reports_by_task_id=qa_reports_by_task_id,
                qa_artifact_ids_by_task_id=qa_artifact_ids_by_task_id,
                branch_reports_by_task_id=branch_reports_by_task_id,
                branch_artifact_ids_by_task_id=branch_artifact_ids_by_task_id,
                module_delivery_bundles_by_branch_id=module_delivery_bundles_by_branch_id,
            )
            module_delivery_bundle_ids.extend(batch_module_bundle_artifact_ids)
            for branch_task_id, bundle in batch_module_bundles.items():
                module_delivery_bundles_by_branch_id[branch_task_id] = bundle
                if bundle.status != QAStatus.PASS:
                    ready_for_gate_b = False

        repository_report = self._evaluate_repository_quality(
            contracts,
            execution_reports=tuple(execution_reports_by_task_id.values()),
        )
        self._record_operation(
            mission_id=active_mission.mission_id,
            module="qa",
            entity="repository",
            verb="evaluate",
            status=self._operation_status_for_qa(repository_report.status),
            trace_id=self._repository_trace_id(active_mission.mission_id),
            details={
                "summary": repository_report.summary,
                "failed_checks": tuple(
                    check.name
                    for check in repository_report.checks
                    if check.status != CheckStatus.PASS
                ),
            },
        )
        repository_qa_report_id = f"{active_mission.mission_id}:repository_qa_report"
        repository_qa_status = repository_report.status
        self._put_artifact(
            repository_qa_report_id,
            "repository_qa_report",
            repository_report.model_dump(mode="python"),
            "qa",
        )
        active_mission = self._mission_service.attach_artifact(
            active_mission,
            repository_qa_report_id,
        )
        if repository_report.status != QAStatus.PASS:
            ready_for_gate_b = False

        if ready_for_gate_b:
            active_mission = self._mission_service.mark_delivery_ready(active_mission)

        return MissionWorkflowSummary(
            mission=active_mission,
            task_tree_artifact_id=f"{active_mission.mission_id}:task_tree",
            task_contract_ids=tuple(
                f"{active_mission.mission_id}:task_contract:{contract.task_id}"
                for contract in contracts
            ),
            contracts=contracts,
            execution_report_ids=tuple(execution_report_ids),
            qa_report_ids=tuple(qa_report_ids),
            branch_acceptance_report_ids=tuple(branch_acceptance_report_ids),
            module_delivery_bundle_ids=tuple(module_delivery_bundle_ids),
            repository_qa_report_id=repository_qa_report_id,
            repository_qa_status=repository_qa_status,
            ready_for_gate_b=ready_for_gate_b,
        )

    def _execute_contract(
        self,
        *,
        mission_id: str,
        contract: TaskContract,
        executor: CodexExecutor,
    ) -> ContractExecutionOutcome:
        prepared = self._prepare_contract_execution(
            mission_id=mission_id,
            contract=contract,
        )
        worker_outcome = self._execute_prepared_batch(
            mission_id=mission_id,
            prepared_batch=(prepared,),
            executor=executor,
        )[0]
        return self._commit_worker_outcome(
            mission_id=mission_id,
            worker_outcome=worker_outcome,
        )

    def _prepare_contract_execution(
        self,
        *,
        mission_id: str,
        contract: TaskContract,
    ) -> PreparedContractExecution:
        workspace_root = self._workspace_root
        isolated_workspace_used = (
            workspace_root is not None
            and contract.merge_policy.requires_isolated_workspace
        )
        workspace_path = (
            prepare_task_workspace(
                project_root=self._codebase_root,
                workspace_root=workspace_root,
                mission_id=mission_id,
                task_id=contract.task_id,
                owned_paths=contract.filesystem_scope.owned_paths,
                managed_paths=self._workspace_managed_paths(contract),
                readable_paths=contract.filesystem_scope.readable_paths,
                docs=contract.docs,
                tests=contract.tests,
                merge_strategy=contract.merge_policy.strategy.value,
                target_branch=contract.merge_policy.target_branch,
                branch_name=f"{contract.merge_policy.branch_prefix}{contract.task_id}",
            )
            if workspace_root is not None and isolated_workspace_used
            else self._codebase_root
        )
        workspace_mode: str | None = None
        target_branch: str | None = None
        if isolated_workspace_used:
            workspace_record = read_task_workspace_record(workspace_path)
            workspace_mode = _coerce_workspace_metadata_str(
                workspace_record.get("workspace_mode")
            )
            target_branch = _coerce_workspace_metadata_str(
                workspace_record.get("target_branch")
            )
            self._record_operation(
                mission_id=mission_id,
                module="execution",
                entity="workspace",
                verb="prepare",
                status=OperationStatus.SUCCEEDED,
                task_id=contract.task_id,
                trace_id=self._task_trace_id(mission_id, contract.task_id),
                details={
                    "workspace_path": str(workspace_path),
                    "workspace_mode": workspace_mode,
                    "target_branch": target_branch,
                },
            )
        return PreparedContractExecution(
            contract=contract,
            workspace_path=workspace_path,
            isolated_workspace_used=isolated_workspace_used,
            workspace_mode=workspace_mode,
            target_branch=target_branch,
        )

    def _execute_prepared_batch(
        self,
        *,
        mission_id: str,
        prepared_batch: tuple[PreparedContractExecution, ...],
        executor: CodexExecutor,
    ) -> tuple[WorkerExecutionOutcome, ...]:
        if not prepared_batch:
            return ()
        if len(prepared_batch) == 1 or not self._can_run_batch_in_parallel(prepared_batch):
            return tuple(
                self._run_prepared_contract(
                    mission_id=mission_id,
                    prepared=prepared,
                    executor=executor,
                )
                for prepared in prepared_batch
            )

        futures = {}
        with ThreadPoolExecutor(max_workers=len(prepared_batch)) as pool:
            for prepared in prepared_batch:
                future = pool.submit(
                    self._run_prepared_contract,
                    mission_id=mission_id,
                    prepared=prepared,
                    executor=executor,
                )
                futures[future] = prepared.contract.task_id

            outcomes = [future.result() for future in as_completed(futures)]
        return tuple(
            sorted(outcomes, key=lambda item: item.prepared.contract.task_id)
        )

    def _run_prepared_contract(
        self,
        *,
        mission_id: str,
        prepared: PreparedContractExecution,
        executor: CodexExecutor,
    ) -> WorkerExecutionOutcome:
        request = build_execution_request(
            prepared.contract,
            codebase_root=prepared.workspace_path,
        )
        try:
            report = self._execution_service.run(executor, request)
        except ExecutionError as exc:
            report = self._build_executor_failure_report(request, str(exc))
        report = self._attach_patch_metadata(
            mission_id=mission_id,
            report=report,
            workspace_path=prepared.workspace_path,
            isolated_workspace_used=prepared.isolated_workspace_used,
        )
        return WorkerExecutionOutcome(prepared=prepared, report=report)

    def _commit_worker_outcome(
        self,
        *,
        mission_id: str,
        worker_outcome: WorkerExecutionOutcome,
    ) -> ContractExecutionOutcome:
        prepared = worker_outcome.prepared
        contract = prepared.contract
        report = worker_outcome.report
        report_payload = report.model_dump(mode="python")
        adapter_detail_keys = (
            "executor_failure_kind",
            "retry_directive",
            "blocked_reason",
            "adapter_failure_category",
            "adapter_retry_count",
            "adapter_attempt_count",
            "adapter_timeout_seconds",
        )
        adapter_details = {
            key: self._normalize_observability_detail(report_payload.get(key))
            for key in adapter_detail_keys
            if key in report_payload
        }
        self._record_operation(
            mission_id=mission_id,
            module="execution",
            entity="task",
            verb="run",
            status=self._operation_status_for_execution(report.status),
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details=adapter_details,
        )
        report = self._finalize_workspace_merge(
            mission_id=mission_id,
            contract=contract,
            report=report,
            workspace_path=prepared.workspace_path,
            isolated_workspace_used=prepared.isolated_workspace_used,
        )
        self._cleanup_workspace_if_safe(
            mission_id=mission_id,
            contract=contract,
            report=report,
            workspace_path=prepared.workspace_path,
            isolated_workspace_used=prepared.isolated_workspace_used,
        )
        self._mark_retained_workspace_if_needed(
            report=report,
            workspace_path=prepared.workspace_path,
            isolated_workspace_used=prepared.isolated_workspace_used,
            mission_id=mission_id,
        )
        qa_report = self._qa_service.evaluate_execution(contract, report)
        self._record_operation(
            mission_id=mission_id,
            module="qa",
            entity="task",
            verb="evaluate",
            status=self._operation_status_for_qa(qa_report.status),
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details={
                "verdict": qa_report.status.value,
                "blocked_reason": qa_report.blocked_reason,
                "failed_checks": tuple(
                    check.name
                    for check in qa_report.checks
                    if check.status != CheckStatus.PASS
                ),
            },
        )
        return ContractExecutionOutcome(
            contract=contract,
            report=report,
            qa_report=qa_report,
        )

    def _build_contract_batches(
        self,
        task_tree: TaskTree,
        contracts: tuple[TaskContract, ...],
    ) -> tuple[tuple[TaskContract, ...], ...]:
        node_map = {node.task_id: node for node in task_tree.nodes}
        contract_map = {contract.task_id: contract for contract in contracts}
        normalized_contracts = tuple(
            contract.model_copy(
                update={
                    "depends_on": self._expand_branch_dependencies(
                        contract.depends_on,
                        node_map=node_map,
                    )
                }
            )
            for contract in contracts
        )
        candidate_batches = build_execution_batches(normalized_contracts)
        batches: list[tuple[TaskContract, ...]] = []
        for candidate_batch in candidate_batches:
            original_batch = tuple(contract_map[item.task_id] for item in candidate_batch)
            batches.extend(self._partition_batch_for_isolation(original_batch))
        return tuple(batches)

    def _partition_batch_for_isolation(
        self,
        batch: tuple[TaskContract, ...],
    ) -> tuple[tuple[TaskContract, ...], ...]:
        partitions: list[tuple[TaskContract, ...]] = []
        current_partition: list[TaskContract] = []
        for contract in batch:
            if not self._can_run_contract_in_parallel(contract):
                if current_partition:
                    partitions.append(tuple(current_partition))
                    current_partition = []
                partitions.append((contract,))
                continue
            if any(
                self._owned_scope_overlaps(
                    contract.filesystem_scope.owned_paths,
                    existing.filesystem_scope.owned_paths,
                )
                for existing in current_partition
            ):
                partitions.append(tuple(current_partition))
                current_partition = [contract]
                continue
            current_partition.append(contract)
        if current_partition:
            partitions.append(tuple(current_partition))
        return tuple(partitions)

    def _blocked_dependencies(
        self,
        contract: TaskContract,
        *,
        node_map: Mapping[str, TaskNode],
        qa_reports_by_task_id: dict[str, QAReport],
        branch_reports_by_task_id: dict[str, BranchAcceptanceReport],
    ) -> tuple[str, ...]:
        blocked: list[str] = []
        for dependency_id in contract.depends_on:
            dependency_node = node_map.get(dependency_id)
            if dependency_node is not None and dependency_node.node_type == TaskNodeType.BRANCH:
                branch_report = branch_reports_by_task_id.get(dependency_id)
                if branch_report is None or branch_report.status != QAStatus.PASS:
                    blocked.append(dependency_id)
                continue
            qa_report = qa_reports_by_task_id.get(dependency_id)
            if qa_report is None or qa_report.status != QAStatus.PASS:
                blocked.append(dependency_id)
        return tuple(blocked)

    def _build_dependency_blocked_outcome(
        self,
        *,
        mission_id: str,
        contract: TaskContract,
        blocked_dependencies: tuple[str, ...],
    ) -> ContractExecutionOutcome:
        dependency_list = ", ".join(blocked_dependencies)
        report = ExecutionReport(
            task_id=contract.task_id,
            mode=build_execution_request(contract).mode,
            status=ExecutionStatus.BLOCKED,
            summary=(
                f"execution blocked for {contract.task_id} because "
                "dependencies are not satisfied"
            ),
            tests_run=contract.tests,
            decisions=(
                f"execution skipped because dependencies are not satisfied: {dependency_list}",
            ),
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason=f"upstream dependencies not satisfied: {dependency_list}",
        )
        self._record_operation(
            mission_id=mission_id,
            module="execution",
            entity="task",
            verb="run",
            status=OperationStatus.BLOCKED,
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details={"blocked_dependencies": blocked_dependencies},
        )
        qa_report = self._qa_service.evaluate_execution(contract, report)
        self._record_operation(
            mission_id=mission_id,
            module="qa",
            entity="task",
            verb="evaluate",
            status=self._operation_status_for_qa(qa_report.status),
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details={
                "verdict": qa_report.status.value,
                "blocked_reason": qa_report.blocked_reason,
                "failed_checks": tuple(
                    check.name
                    for check in qa_report.checks
                    if check.status != CheckStatus.PASS
                ),
            },
        )
        return ContractExecutionOutcome(
            contract=contract,
            report=report,
            qa_report=qa_report,
        )

    def _finalize_ready_branches(
        self,
        *,
        mission: Mission,
        node_map: Mapping[str, TaskNode],
        qa_reports_by_task_id: dict[str, QAReport],
        branch_reports_by_task_id: dict[str, BranchAcceptanceReport],
    ) -> tuple[Mission, tuple[str, ...], dict[str, BranchAcceptanceReport]]:
        active_mission = mission
        branch_artifact_ids: list[str] = []
        new_reports: dict[str, BranchAcceptanceReport] = {}
        for node in node_map.values():
            if node.node_type != TaskNodeType.BRANCH:
                continue
            if node.task_id in branch_reports_by_task_id:
                continue
            if node.branch_acceptance is None:
                continue
            if any(
                child_task_id not in qa_reports_by_task_id
                for child_task_id in node.children
            ):
                continue
            child_reports = tuple(
                qa_reports_by_task_id[child_task_id]
                for child_task_id in node.children
            )
            branch_report = self._qa_service.evaluate_branch_acceptance(
                node,
                child_reports,
                working_directory=self._codebase_root,
            )
            branch_artifact_id = (
                f"{active_mission.mission_id}:branch_acceptance_report:{node.task_id}"
            )
            self._put_artifact(
                branch_artifact_id,
                "branch_acceptance_report",
                branch_report.model_dump(),
                "qa",
            )
            active_mission = self._mission_service.attach_artifact(
                active_mission,
                branch_artifact_id,
            )
            self._record_operation(
                mission_id=active_mission.mission_id,
                module="qa",
                entity="branch",
                verb="compose",
                status=self._operation_status_for_qa(branch_report.status),
                task_id=node.task_id,
                trace_id=self._branch_trace_id(active_mission.mission_id, node.task_id),
                details={
                    "child_task_ids": branch_report.child_task_ids,
                    "blocked_reason": branch_report.blocked_reason,
                    "failed_checks": tuple(
                        check.name
                        for check in branch_report.checks
                        if check.status != CheckStatus.PASS
                    ),
                },
            )
            branch_artifact_ids.append(branch_artifact_id)
            new_reports[node.task_id] = branch_report
        return active_mission, tuple(branch_artifact_ids), new_reports

    def _finalize_module_delivery_bundles(
        self,
        *,
        mission: Mission,
        node_map: Mapping[str, TaskNode],
        contract_map: Mapping[str, TaskContract],
        contract_ids_by_task_id: Mapping[str, str],
        execution_reports_by_task_id: Mapping[str, ExecutionReport],
        execution_artifact_ids_by_task_id: Mapping[str, str],
        qa_reports_by_task_id: Mapping[str, QAReport],
        qa_artifact_ids_by_task_id: Mapping[str, str],
        branch_reports_by_task_id: Mapping[str, BranchAcceptanceReport],
        branch_artifact_ids_by_task_id: Mapping[str, str],
        module_delivery_bundles_by_branch_id: Mapping[str, ModuleDeliveryBundle],
    ) -> tuple[Mission, tuple[str, ...], dict[str, ModuleDeliveryBundle]]:
        active_mission = mission
        bundle_artifact_ids: list[str] = []
        new_bundles: dict[str, ModuleDeliveryBundle] = {}

        for node in node_map.values():
            if node.node_type != TaskNodeType.BRANCH:
                continue
            if node.task_id in module_delivery_bundles_by_branch_id:
                continue
            branch_report = branch_reports_by_task_id.get(node.task_id)
            if branch_report is None:
                continue
            bundle = self._qa_service.compose_module_delivery_bundle(
                branch_node=node,
                contracts_by_task_id=contract_map,
                execution_reports_by_task_id=execution_reports_by_task_id,
                qa_reports_by_task_id=qa_reports_by_task_id,
                branch_report=branch_report,
                contract_ids_by_task_id=contract_ids_by_task_id,
                execution_report_ids_by_task_id=execution_artifact_ids_by_task_id,
                qa_report_ids_by_task_id=qa_artifact_ids_by_task_id,
                branch_acceptance_report_id=branch_artifact_ids_by_task_id.get(node.task_id),
            )
            bundle_artifact_id = (
                f"{active_mission.mission_id}:module_delivery_bundle:{node.task_id}"
            )
            self._put_artifact(
                bundle_artifact_id,
                "module_delivery_bundle",
                bundle.model_dump(mode="python"),
                "domain_delivery_lead",
            )
            active_mission = self._mission_service.attach_artifact(
                active_mission,
                bundle_artifact_id,
            )
            self._record_operation(
                mission_id=active_mission.mission_id,
                module="qa",
                entity="module_delivery",
                verb="bundle",
                status=self._operation_status_for_qa(bundle.status),
                task_id=node.task_id,
                trace_id=self._branch_trace_id(active_mission.mission_id, node.task_id),
                details={
                    "module": bundle.module,
                    "blocked_reason": bundle.blocked_reason,
                    "review_findings": bundle.review_findings,
                },
            )
            bundle_artifact_ids.append(bundle_artifact_id)
            new_bundles[node.task_id] = bundle

        return active_mission, tuple(bundle_artifact_ids), new_bundles

    def _expand_branch_dependencies(
        self,
        dependency_ids: tuple[str, ...],
        *,
        node_map: Mapping[str, TaskNode],
    ) -> tuple[str, ...]:
        expanded: list[str] = []
        for dependency_id in dependency_ids:
            dependency_node = node_map.get(dependency_id)
            if dependency_node is None or dependency_node.node_type != TaskNodeType.BRANCH:
                expanded.append(dependency_id)
                continue
            expanded.extend(self._branch_leaf_dependencies(dependency_id, node_map=node_map))
        return tuple(dict.fromkeys(expanded))

    def _branch_leaf_dependencies(
        self,
        branch_task_id: str,
        *,
        node_map: Mapping[str, TaskNode],
    ) -> tuple[str, ...]:
        node = node_map[branch_task_id]
        if node.node_type != TaskNodeType.BRANCH:
            return (branch_task_id,)
        leaf_dependencies: list[str] = []
        for child_task_id in node.children:
            child_node = node_map.get(child_task_id)
            if child_node is not None and child_node.node_type == TaskNodeType.BRANCH:
                leaf_dependencies.extend(
                    self._branch_leaf_dependencies(child_task_id, node_map=node_map)
                )
                continue
            leaf_dependencies.append(child_task_id)
        return tuple(dict.fromkeys(leaf_dependencies))

    def _can_run_batch_in_parallel(
        self,
        prepared_batch: tuple[PreparedContractExecution, ...],
    ) -> bool:
        return (
            len(prepared_batch) > 1
            and all(prepared.isolated_workspace_used for prepared in prepared_batch)
        )

    def _can_run_contract_in_parallel(self, contract: TaskContract) -> bool:
        return (
            self._workspace_root is not None
            and contract.merge_policy.requires_isolated_workspace
        )

    def _owned_scope_overlaps(
        self,
        left: tuple[str, ...],
        right: tuple[str, ...],
    ) -> bool:
        return any(
            self._paths_overlap(left_path, right_path)
            for left_path in left
            for right_path in right
        )

    @staticmethod
    def _paths_overlap(left: str, right: str) -> bool:
        left_normalized = left.rstrip("/")
        right_normalized = right.rstrip("/")
        return (
            left_normalized == right_normalized
            or left_normalized.startswith(f"{right_normalized}/")
            or right_normalized.startswith(f"{left_normalized}/")
        )

    def _workspace_managed_paths(self, contract: TaskContract) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                (
                    *contract.filesystem_scope.owned_paths,
                    *contract.docs,
                )
            )
        )

    def _evaluate_repository_quality(
        self,
        contracts: tuple[TaskContract, ...],
        *,
        execution_reports: tuple[ExecutionReport, ...] | None = None,
    ) -> RepositoryQAReport:
        python_files = self._collect_scoped_python_files(contracts)
        if not python_files:
            return RepositoryQAReport(
                status=QAStatus.PASS,
                summary="repository checks skipped because scoped paths contain no python files",
                checks=(
                    CheckResult(
                        name="repository_scope",
                        status=CheckStatus.PASS,
                        detail="no python files found in scoped contract paths",
                    ),
                ),
            )
        test_files = tuple(
            path
            for path in python_files
            if path.name.startswith("test_") or "tests" in path.parts
        )
        init_files = tuple(path for path in python_files if path.name == "__init__.py")
        try:
            touched_python_files = self._collect_touched_python_files(
                python_files=python_files,
                execution_reports=execution_reports,
            )
            return self._qa_service.evaluate_repository(
                test_files=test_files,
                python_files=python_files,
                init_files=init_files,
                config=self._repository_check_config,
                touched_python_files=touched_python_files,
            )
        except QAError as exc:
            # Keep repository QA machine-readable even when configuration is incomplete.
            return RepositoryQAReport(
                status=QAStatus.FAIL,
                summary="repository checks failed because repository layout is incomplete",
                checks=(
                    CheckResult(
                        name="repository_layout",
                        status=CheckStatus.FAIL,
                        detail=str(exc),
                    ),
                ),
            )

    def _collect_touched_python_files(
        self,
        *,
        python_files: tuple[Path, ...],
        execution_reports: tuple[ExecutionReport, ...] | None,
    ) -> tuple[Path, ...] | None:
        if execution_reports is None:
            return None
        python_files_by_relative_path = {
            path.relative_to(self._codebase_root).as_posix(): path
            for path in python_files
            if path.is_file() and path.suffix == ".py"
        }
        touched_paths: list[Path] = []
        for report in execution_reports:
            for raw_path in (
                *report.patch_changed_files,
                *report.changed_files,
                *report.docs_updated,
            ):
                normalized = raw_path.strip().rstrip("/")
                if not normalized:
                    continue
                if normalized.endswith(".py"):
                    path = python_files_by_relative_path.get(normalized)
                    if path is not None:
                        touched_paths.append(path)
                    continue
                prefix = normalized + "/"
                touched_paths.extend(
                    path
                    for relative_path, path in python_files_by_relative_path.items()
                    if relative_path.startswith(prefix)
                )
        return tuple(dict.fromkeys(touched_paths))

    def _is_repository_file(self, path: Path) -> bool:
        ignored_names = {
            ".git",
            ".codemesh",
            ".venv",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".mypy_cache",
            "node_modules",
            "build",
            "dist",
        }
        return not any(part in ignored_names for part in path.parts)

    def _collect_scoped_python_files(self, contracts: tuple[TaskContract, ...]) -> tuple[Path, ...]:
        scoped_paths: list[Path] = []
        for contract in contracts:
            for raw_path in (
                *contract.filesystem_scope.owned_paths,
                *contract.filesystem_scope.readable_paths,
                *contract.tests,
                *contract.docs,
            ):
                normalized = raw_path.rstrip("/")
                if not normalized:
                    continue
                scoped_paths.append(self._codebase_root / normalized)

        files: set[Path] = set()
        for scoped_path in scoped_paths:
            if scoped_path.is_file() and scoped_path.suffix == ".py":
                if self._is_repository_file(scoped_path):
                    files.add(scoped_path)
                continue
            if not scoped_path.exists() or not scoped_path.is_dir():
                continue
            for candidate in scoped_path.rglob("*.py"):
                if self._is_repository_file(candidate):
                    files.add(candidate)
        return tuple(sorted(files))

    def _finalize_workspace_merge(
        self,
        *,
        mission_id: str,
        contract: TaskContract,
        report: ExecutionReport,
        workspace_path: Path,
        isolated_workspace_used: bool,
    ) -> ExecutionReport:
        if (
            not isolated_workspace_used
            or report.status != ExecutionStatus.SUCCEEDED
            or contract.merge_policy.strategy.value != "task_branch"
        ):
            return report

        try:
            merged_paths = merge_task_workspace(
                project_root=self._codebase_root,
                workspace_root=workspace_path,
                owned_paths=contract.filesystem_scope.owned_paths,
                managed_paths=self._workspace_managed_paths(contract),
            )
        except WorkspaceMergeConflictError as exc:
            conflict_detail = str(exc)
            manual_resolution_risk = (
                f"workspace merge into {contract.merge_policy.target_branch} "
                "requires manual resolution"
            )
            failure_status = (
                OperationStatus.FAILED
                if contract.merge_policy.conflict_policy == MergeConflictPolicy.ABORT
                else OperationStatus.BLOCKED
            )
            self._record_operation(
                mission_id=mission_id,
                module="execution",
                entity="workspace",
                verb="merge",
                status=failure_status,
                task_id=contract.task_id,
                trace_id=self._task_trace_id(mission_id, contract.task_id),
                details={
                    "target_branch": contract.merge_policy.target_branch,
                    "reason": conflict_detail,
                    "conflict_policy": contract.merge_policy.conflict_policy.value,
                },
            )
            if contract.merge_policy.conflict_policy == MergeConflictPolicy.ABORT:
                return self._replace_report(
                    report,
                    status=ExecutionStatus.FAILED,
                    summary=(
                        f"{report.summary}; merge into "
                        f"{contract.merge_policy.target_branch} aborted"
                    ),
                    decisions=(
                        *report.decisions,
                        f"workspace merge conflict: {conflict_detail}",
                    ),
                    unresolved_risks=tuple(
                        dict.fromkeys((*report.unresolved_risks, manual_resolution_risk))
                    ),
                    retry_directive=RetryDirective.ABORT,
                    blocked_reason=None,
                )
            return self._replace_report(
                report,
                status=ExecutionStatus.BLOCKED,
                summary=(
                    f"{report.summary}; merge into "
                    f"{contract.merge_policy.target_branch} blocked"
                ),
                decisions=(
                    *report.decisions,
                    f"workspace merge conflict: {conflict_detail}",
                ),
                unresolved_risks=tuple(
                    dict.fromkeys((*report.unresolved_risks, manual_resolution_risk))
                ),
                retry_directive=RetryDirective.ESCALATE,
                blocked_reason=conflict_detail,
            )

        self._record_operation(
            mission_id=mission_id,
            module="execution",
            entity="workspace",
            verb="merge",
            status=OperationStatus.SUCCEEDED,
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details={
                "merged_paths": merged_paths,
                "target_branch": contract.merge_policy.target_branch,
            },
        )
        return self._replace_report(
            report,
            decisions=(
                *report.decisions,
                (
                    f"merged {len(merged_paths)} owned path(s) "
                    f"into {contract.merge_policy.target_branch}"
                ),
            ),
        )

    def _attach_patch_metadata(
        self,
        *,
        mission_id: str,
        report: ExecutionReport,
        workspace_path: Path,
        isolated_workspace_used: bool,
    ) -> ExecutionReport:
        if (
            self._workspace_root is None
            or self._patch_root is None
            or not isolated_workspace_used
        ):
            return report

        patch = write_task_patch(
            project_root=self._codebase_root,
            workspace_root=workspace_path,
            patch_root=self._patch_root,
            mission_id=mission_id,
            task_id=report.task_id,
            tracked_paths=_coerce_workspace_metadata_paths(
                read_task_workspace_record(workspace_path).get("visible_paths")
            ),
        )
        return report.model_copy(
            update={
                "patch_changed_files": patch.changed_files,
                "patch_empty": patch.is_empty,
                "patch_path": str(patch.patch_path),
            }
        )

    def _cleanup_workspace_if_safe(
        self,
        *,
        mission_id: str,
        contract: TaskContract,
        report: ExecutionReport,
        workspace_path: Path,
        isolated_workspace_used: bool,
    ) -> None:
        if (
            not isolated_workspace_used
            or self._workspace_root is None
            or report.status != ExecutionStatus.SUCCEEDED
            or contract.merge_policy.strategy.value != "task_branch"
        ):
            return
        cleanup_task_workspace(
            project_root=self._codebase_root,
            workspace_root=workspace_path,
            drop_branch=True,
        )
        self._record_operation(
            mission_id=mission_id,
            module="execution",
            entity="workspace",
            verb="cleanup",
            status=OperationStatus.SUCCEEDED,
            task_id=contract.task_id,
            trace_id=self._task_trace_id(mission_id, contract.task_id),
            details={"workspace_path": str(workspace_path)},
        )

    def _mark_retained_workspace_if_needed(
        self,
        *,
        report: ExecutionReport,
        workspace_path: Path,
        isolated_workspace_used: bool,
        mission_id: str,
    ) -> None:
        if not isolated_workspace_used or report.status == ExecutionStatus.SUCCEEDED:
            return
        metadata = read_task_workspace_record(workspace_path)
        if metadata.get("lifecycle_status") == WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
            self._record_operation(
                mission_id=mission_id,
                module="execution",
                entity="workspace",
                verb="retain",
                status=OperationStatus.BLOCKED,
                task_id=report.task_id,
                trace_id=self._task_trace_id(mission_id, report.task_id),
                details={
                    "workspace_path": str(workspace_path),
                    "reason": metadata.get("finalized_reason"),
                    "lifecycle_status": metadata.get("lifecycle_status"),
                },
            )
            return
        reason = (
            "execution_failed"
            if report.status == ExecutionStatus.FAILED
            else "execution_blocked"
        )
        mark_task_workspace(
            workspace_root=workspace_path,
            lifecycle_status=WorkspaceLifecycleStatus.RETAINED,
            reason=reason,
        )
        self._record_operation(
            mission_id=mission_id,
            module="execution",
            entity="workspace",
            verb="retain",
            status=self._operation_status_for_execution(report.status),
            task_id=report.task_id,
            trace_id=self._task_trace_id(mission_id, report.task_id),
            details={
                "workspace_path": str(workspace_path),
                "reason": reason,
            },
        )

    def _record_operation(
        self,
        *,
        mission_id: str,
        module: str,
        entity: str,
        verb: str,
        status: OperationStatus,
        task_id: str | None = None,
        trace_id: str | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        self._observability_store.append(
            mission_id=mission_id,
            module=module,
            entity=entity,
            verb=verb,
            status=status,
            task_id=task_id,
            trace_id=trace_id,
            details=details,
        )

    @staticmethod
    def _task_trace_id(mission_id: str, task_id: str) -> str:
        return f"{mission_id}:task:{task_id}"

    @staticmethod
    def _branch_trace_id(mission_id: str, branch_task_id: str) -> str:
        return f"{mission_id}:branch:{branch_task_id}"

    @staticmethod
    def _repository_trace_id(mission_id: str) -> str:
        return f"{mission_id}:repository:qa"

    @staticmethod
    def _operation_status_for_execution(status: ExecutionStatus) -> OperationStatus:
        if status == ExecutionStatus.SUCCEEDED:
            return OperationStatus.SUCCEEDED
        if status == ExecutionStatus.FAILED:
            return OperationStatus.FAILED
        return OperationStatus.BLOCKED

    @staticmethod
    def _operation_status_for_qa(status: QAStatus) -> OperationStatus:
        if status == QAStatus.PASS:
            return OperationStatus.SUCCEEDED
        if status == QAStatus.FAIL:
            return OperationStatus.FAILED
        return OperationStatus.BLOCKED

    def _replace_report(self, report: ExecutionReport, **updates: object) -> ExecutionReport:
        payload = report.model_dump(mode="python")
        payload.update(updates)
        return ExecutionReport.model_validate(payload)

    @staticmethod
    def _normalize_observability_detail(value: object) -> object:
        if hasattr(value, "value"):
            return value.value
        return value

    def _build_executor_failure_report(
        self,
        request: ExecutionRequest,
        reason: str,
    ) -> ExecutionReport:
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.BLOCKED,
            summary=f"executor protocol failure blocked {request.task_id}",
            tests_run=request.contract.tests,
            decisions=("execution service translated executor failure into blocked report",),
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason=reason,
        )

    def _put_artifact(
        self,
        artifact_id: str,
        artifact_type: ArtifactType,
        content: dict[str, object],
        produced_by: str,
    ) -> None:
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type=artifact_type,
                produced_by=produced_by,
                content=content,
            )
        )
