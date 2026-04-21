from __future__ import annotations

from pathlib import Path

from codemesh.artifacts import ArtifactEnvelope, ArtifactStore, ArtifactType
from codemesh.decision import DecisionBundle, DecisionService
from codemesh.execution import (
    CodexExecutor,
    ExecutionError,
    ExecutionReport,
    ExecutionRequest,
    ExecutionService,
    ExecutionStatus,
    RetryDirective,
    UnavailableExecutor,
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
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.governance import FailureRecord, GovernanceService, GovernanceSummary
from codemesh.planning import (
    BranchAcceptance,
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    MergeConflictPolicy,
    PlanningService,
    TaskContract,
    TaskNode,
    TaskNodeType,
    TaskTree,
    Traceability,
)
from codemesh.qa import (
    AcceptanceSummary,
    CheckResult,
    CheckStatus,
    QAError,
    QAReport,
    QAService,
    QAStatus,
    RepositoryCheckConfig,
    RepositoryQAReport,
)
from codemesh.shared import StrictModel

from .models import Mission
from .service import MissionService


def _coerce_workspace_metadata_paths(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item)


class MissionRunResult(StrictModel):
    mission: Mission
    decision_bundle: DecisionBundle
    task_tree: TaskTree
    task_contract: TaskContract
    execution_report: ExecutionReport
    qa_report: QAReport
    acceptance_summary: AcceptanceSummary
    governance_summary: GovernanceSummary


class MissionPipelineService:
    def __init__(
        self,
        *,
        artifact_store: ArtifactStore,
        mission_service: MissionService,
        decision_service: DecisionService,
        planning_service: PlanningService,
        execution_service: ExecutionService,
        qa_service: QAService,
        governance_service: GovernanceService,
        project_root: str | Path = ".",
        workspace_root: str | Path | None = None,
        patch_root: str | Path | None = None,
        executor: CodexExecutor | None = None,
        repository_check_config: RepositoryCheckConfig | None = None,
    ) -> None:
        self._artifact_store = artifact_store
        self._mission_service = mission_service
        self._decision_service = decision_service
        self._planning_service = planning_service
        self._execution_service = execution_service
        self._qa_service = qa_service
        self._governance_service = governance_service
        self._project_root = Path(project_root).expanduser().resolve()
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
        self._executor = executor or UnavailableExecutor(
            reason=(
                "no real executor configured for mission pipeline; pass executor "
                "or executor_command explicitly"
            )
        )
        self._repository_check_config = repository_check_config

    def run_demo(self, raw_request: str) -> MissionRunResult:
        mission = self._mission_service.create_mission(raw_request)
        mission = self._mission_service.start_deciding(mission)

        decision_bundle = self._decision_service.build_bundle(raw_request)
        mission = self._store_artifact(
            mission,
            "mission_brief",
            "product_strategist",
            decision_bundle.mission_brief,
        )
        mission = self._store_artifact(
            mission,
            "product_document",
            "product_integrator",
            decision_bundle.product_document,
        )
        mission = self._store_artifact(
            mission,
            "option_memo",
            "product_integrator",
            decision_bundle.option_memo,
        )

        mission = self._mission_service.open_gate(mission, GateName.GATE_A)
        mission = self._mission_service.apply_gate_decision(
            mission,
            GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
        )
        architecture_document = self._planning_service.build_architecture_document(
            product_document=decision_bundle.product_document,
            mission_brief=decision_bundle.mission_brief,
            option_memo=decision_bundle.option_memo,
            modules=decision_bundle.option_memo.modules,
            product_document_ref=f"product_document:{mission.mission_id}",
        )
        mission = self._store_artifact(
            mission,
            "architecture_document",
            "architecture_integrator",
            architecture_document,
        )
        goal_brief = decision_bundle.mission_brief.as_goal_brief()
        mission = self._store_artifact(
            mission,
            "goal_brief",
            "goal_brief_compiler",
            goal_brief,
        )
        mission = self._mission_service.open_gate(mission, GateName.GATE_B)
        mission = self._mission_service.apply_gate_decision(
            mission,
            GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
        )

        task_tree, task_contract = self._build_demo_plan(
            mission_id=mission.mission_id,
            bundle=decision_bundle,
            product_document_ref=f"product_document:{mission.mission_id}",
            goal_brief_ref=f"goal_brief:{mission.mission_id}",
            architecture_document_ref=f"architecture_document:{mission.mission_id}",
        )
        mission = self._store_raw_artifact(mission, "task_tree", "planner", task_tree)
        mission = self._store_raw_artifact(mission, "task_contract", "planner", task_contract)

        mission = self._mission_service.start_execution(mission)
        codebase_root = (
            prepare_task_workspace(
                project_root=self._project_root,
                workspace_root=self._workspace_root,
                mission_id=mission.mission_id,
                task_id=task_contract.task_id,
                owned_paths=task_contract.filesystem_scope.owned_paths,
                merge_strategy=task_contract.merge_policy.strategy.value,
                target_branch=task_contract.merge_policy.target_branch,
                branch_name=f"{task_contract.merge_policy.branch_prefix}{task_contract.task_id}",
            )
            if (
                self._workspace_root is not None
                and task_contract.merge_policy.requires_isolated_workspace
            )
            else self._project_root
        )
        request = build_execution_request(
            task_contract,
            codebase_root=codebase_root,
        )
        try:
            execution_report = self._execution_service.run(self._executor, request)
        except ExecutionError as exc:
            execution_report = self._build_executor_failure_report(request, str(exc))
        isolated_workspace_used = (
            self._workspace_root is not None
            and task_contract.merge_policy.requires_isolated_workspace
        )
        execution_report = self._attach_patch_metadata(
            mission_id=mission.mission_id,
            report=execution_report,
            workspace_path=codebase_root,
            isolated_workspace_used=isolated_workspace_used,
        )
        execution_report = self._finalize_workspace_merge(
            contract=task_contract,
            report=execution_report,
            workspace_path=codebase_root,
            isolated_workspace_used=isolated_workspace_used,
        )
        self._cleanup_workspace_if_safe(
            contract=task_contract,
            report=execution_report,
            workspace_path=codebase_root,
            isolated_workspace_used=isolated_workspace_used,
        )
        self._mark_retained_workspace_if_needed(
            report=execution_report,
            workspace_path=codebase_root,
            isolated_workspace_used=isolated_workspace_used,
        )
        mission = self._store_raw_artifact(
            mission,
            "execution_report",
            "executor",
            execution_report,
        )

        qa_report = self._qa_service.evaluate_execution(task_contract, execution_report)
        acceptance_summary = self._qa_service.summarize_acceptance(qa_report)
        mission = self._store_raw_artifact(mission, "qa_report", "qa", qa_report)
        repository_report = self._evaluate_repository_quality(
            (task_contract,),
            execution_reports=(execution_report,),
        )
        mission = self._store_raw_artifact(
            mission,
            "repository_qa_report",
            "qa",
            repository_report,
        )

        failures: tuple[FailureRecord, ...] = ()
        if (
            execution_report.status != ExecutionStatus.SUCCEEDED
            or qa_report.status.value != "pass"
            or repository_report.status != QAStatus.PASS
            or execution_report.unresolved_risks
        ):
            failure = self._governance_service.record_failure(
                source=execution_report.task_id,
                summary=execution_report.summary,
                retry_directive=execution_report.retry_directive.value
                if execution_report.retry_directive is not None
                else None,
                unresolved_risks=execution_report.unresolved_risks,
                artifact_refs=(
                    f"execution_report:{mission.mission_id}",
                    f"qa_report:{mission.mission_id}",
                    f"repository_qa_report:{mission.mission_id}",
                ),
            )
            failures = (failure,)
        governance_summary = GovernanceSummary(failures=failures)
        if (
            execution_report.status == ExecutionStatus.SUCCEEDED
            and qa_report.status.value == "pass"
            and repository_report.status == QAStatus.PASS
        ):
            mission = self._mission_service.mark_delivery_ready(mission)
            decision_log = self._governance_service.record_decision(
                mission.mission_id,
                summary="demo pipeline executed end-to-end",
                artifact_refs=mission.artifact_ids,
            )
            governance_summary = self._governance_service.summarize(
                decisions=(decision_log,),
                failures=failures,
            )
            if governance_summary.proposals:
                pass
            else:
                mission = self._mission_service.close_governance(mission)
        return MissionRunResult(
            mission=mission,
            decision_bundle=decision_bundle,
            task_tree=task_tree,
            task_contract=task_contract,
            execution_report=execution_report,
            qa_report=qa_report,
            acceptance_summary=acceptance_summary,
            governance_summary=governance_summary,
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
            path.relative_to(self._project_root).as_posix(): path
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
                if not normalized.endswith(".py"):
                    continue
                path = python_files_by_relative_path.get(normalized)
                if path is not None:
                    touched_paths.append(path)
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

    def _collect_scoped_python_files(
        self,
        contracts: tuple[TaskContract, ...],
    ) -> tuple[Path, ...]:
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
                scoped_paths.append(self._project_root / normalized)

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
            project_root=self._project_root,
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
            project_root=self._project_root,
            workspace_root=workspace_path,
            drop_branch=True,
        )

    def _mark_retained_workspace_if_needed(
        self,
        *,
        report: ExecutionReport,
        workspace_path: Path,
        isolated_workspace_used: bool,
    ) -> None:
        if not isolated_workspace_used or report.status == ExecutionStatus.SUCCEEDED:
            return
        metadata = read_task_workspace_record(workspace_path)
        if metadata.get("lifecycle_status") == WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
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

    def _finalize_workspace_merge(
        self,
        *,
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
                project_root=self._project_root,
                workspace_root=workspace_path,
                owned_paths=contract.filesystem_scope.owned_paths,
            )
        except WorkspaceMergeConflictError as exc:
            conflict_detail = str(exc)
            manual_resolution_risk = (
                f"workspace merge into {contract.merge_policy.target_branch} "
                "requires manual resolution"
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

    def _replace_report(self, report: ExecutionReport, **updates: object) -> ExecutionReport:
        payload = report.model_dump(mode="python")
        payload.update(updates)
        return ExecutionReport.model_validate(payload)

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

    def _build_demo_plan(
        self,
        *,
        mission_id: str,
        bundle: DecisionBundle,
        product_document_ref: str,
        goal_brief_ref: str,
        architecture_document_ref: str,
    ) -> tuple[TaskTree, TaskContract]:
        module_name = bundle.option_memo.modules[0]
        process_doc_path = f"src/codemesh/{module_name}/PROCESS.md"
        readme_path = f"src/codemesh/{module_name}/README.md"
        task_tree = self._planning_service.build_task_tree(
            [
                TaskNode(
                    task_id="T-1",
                    name="bootstrap mission slice",
                    node_type=TaskNodeType.LEAF,
                ),
                TaskNode(
                    task_id="B-1",
                    name="demo delivery branch",
                    node_type=TaskNodeType.BRANCH,
                    children=("T-1",),
                    branch_acceptance=BranchAcceptance(
                        acceptance_checks=("PYTHONPATH=src python3 -m pytest tests -q",),
                    ),
                ),
            ]
        )
        contract = self._planning_service.build_contract(
            TaskContract(
                task_id="T-1",
                title="bootstrap mission slice",
                goal=bundle.mission_brief.goal,
                module=module_name,
                scope_description=(
                    "Build the first bounded backend slice and avoid modifying "
                    "unrelated modules."
                ),
                inputs=(
                    f"option_memo:{mission_id}",
                    f"mission_brief:{mission_id}",
                    product_document_ref,
                    goal_brief_ref,
                    architecture_document_ref,
                ),
                outputs=("task_tree", "execution_report", "qa_report"),
                tests=("tests/app/test_bootstrap.py",),
                docs=(process_doc_path, readme_path),
                acceptance=("execution report and qa report are produced",),
                filesystem_scope=FilesystemScope(
                    owned_paths=(f"src/codemesh/{module_name}/",),
                    readable_paths=("src/codemesh/shared/",),
                ),
                import_policy=ImportPolicy(),
                traceability=Traceability(
                    option_memo_ref=f"option_memo:{mission_id}",
                    mission_brief_ref=f"mission_brief:{mission_id}",
                    product_document_ref=product_document_ref,
                    goal_brief_ref=goal_brief_ref,
                    architecture_document_ref=architecture_document_ref,
                    architecture_module=module_name,
                    acceptance_criteria_refs=bundle.mission_brief.acceptance_criteria,
                    decision_rationale=bundle.option_memo.rationale,
                ),
                execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
            )
        )
        return task_tree, contract

    def _store_artifact(
        self,
        mission: Mission,
        prefix: str,
        produced_by: str,
        model: StrictModel,
    ) -> Mission:
        artifact_id = f"{prefix}:{mission.mission_id}"
        self._artifact_store.put(
            ArtifactEnvelope.from_model(
                artifact_id,
                model,
                produced_by=produced_by,
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)

    def _store_raw_artifact(
        self,
        mission: Mission,
        prefix: ArtifactType,
        produced_by: str,
        model: StrictModel,
    ) -> Mission:
        artifact_id = f"{prefix}:{mission.mission_id}"
        self._artifact_store.put(
            ArtifactEnvelope(
                artifact_id=artifact_id,
                artifact_type=prefix,
                produced_by=produced_by,
                content=model.model_dump(mode="python"),
            )
        )
        return self._mission_service.attach_artifact(mission, artifact_id)
