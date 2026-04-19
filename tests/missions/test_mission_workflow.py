from __future__ import annotations

import shlex
import sys
import threading
import time
from pathlib import Path

from codemesh.artifacts import ArtifactStore
from codemesh.execution import (
    ExecutionError,
    ExecutionReport,
    ExecutionService,
    ExecutionStatus,
    RetryDirective,
    StubExecutor,
    WorkspaceLifecycleStatus,
    WorkspaceMergeBlockReason,
    WorkspaceMergeConflictError,
    mark_task_workspace_merge_blocked,
    read_task_workspace_record,
)
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionPhase, MissionService, MissionWorkflowService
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
from codemesh.qa import QAService, QAStatus, RepositoryCommandCheck


def _approved_planning_mission() -> tuple[MissionService, object]:
    mission_service = MissionService()
    mission = mission_service.create_mission("Build a user service")
    mission = mission_service.open_gate(mission_service.start_deciding(mission), GateName.GATE_A)
    mission = mission_service.apply_gate_decision(
        mission,
        GateDecision(gate=GateName.GATE_A, action=GateAction.APPROVE),
    )
    mission = mission_service.open_gate(mission, GateName.GATE_B)
    mission = mission_service.apply_gate_decision(
        mission,
        GateDecision(gate=GateName.GATE_B, action=GateAction.APPROVE),
    )
    return mission_service, mission


def build_workflow(mission_service: MissionService) -> MissionWorkflowService:
    return MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=".",
        workspace_root=None,
        patch_root=None,
    )


def _manual_contract(
    task_id: str,
    *,
    module: str,
    depends_on: tuple[str, ...] = (),
    inputs: tuple[str, ...] | None = None,
    owned_paths: tuple[str, ...] | None = None,
) -> TaskContract:
    process_doc_path = f"src/codemesh/{module}/PROCESS.md"
    readme_path = f"src/codemesh/{module}/README.md"
    return TaskContract(
        task_id=task_id,
        title=f"title for {task_id}",
        goal=f"goal for {task_id}",
        module=module,
        scope_description=f"Implement {task_id} within module {module}.",
        depends_on=depends_on,
        inputs=depends_on if inputs is None else inputs,
        tests=(f"tests/{module}/",),
        docs=(process_doc_path, readme_path),
        acceptance=(f"{task_id} passes",),
        filesystem_scope=FilesystemScope(
            owned_paths=owned_paths or (f"src/codemesh/{module}/",)
        ),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref="option_memo_v1.md",
            architecture_module=module,
            acceptance_criteria_refs=(f"{task_id}-criterion",),
            decision_rationale=f"deliver {task_id}",
        ),
        execution_protocol=ExecutionProtocol(process_doc_path=process_doc_path),
    )


def test_plan_foundation_stores_tree_and_contracts() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)

    summary = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    assert summary.mission.phase == MissionPhase.PLANNING
    assert summary.task_tree_artifact_id.endswith(":task_tree")
    assert len(summary.task_contract_ids) == 2
    assert len(summary.contracts) == 2
    assert len(summary.mission.artifact_ids) == 3


def test_plan_foundation_supports_multiple_modules() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)

    summary = workflow.plan_foundation(
        mission,
        modules=("app", "api"),
        goal="bootstrap app and api modules",
        acceptance_criteria=("tests pass",),
    )

    assert summary.mission.phase == MissionPhase.PLANNING
    assert len(summary.task_contract_ids) == 4
    assert len(summary.contracts) == 4
    assert len(summary.mission.artifact_ids) == 5


def test_execute_foundation_marks_delivery_ready_when_all_pass() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=StubExecutor(),
    )

    assert executed.ready_for_gate_b is True
    assert executed.mission.phase == MissionPhase.GOVERNING
    assert executed.mission.current_gate == GateName.GATE_C
    assert len(executed.execution_report_ids) == 2
    assert len(executed.qa_report_ids) == 2
    assert len(executed.module_delivery_bundle_ids) == 1


def test_execute_foundation_marks_delivery_ready_for_multiple_modules() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)
    planned = workflow.plan_foundation(
        mission,
        modules=("app", "api"),
        goal="bootstrap app and api modules",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=StubExecutor(),
    )

    assert executed.ready_for_gate_b is True
    assert executed.mission.phase == MissionPhase.GOVERNING
    assert executed.mission.current_gate == GateName.GATE_C
    assert len(executed.execution_report_ids) == 4
    assert len(executed.qa_report_ids) == 4
    assert len(executed.branch_acceptance_report_ids) == 2
    assert len(executed.module_delivery_bundle_ids) == 2


def test_execute_foundation_fails_repository_command_checks_when_configured(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "__all__ = ['VALUE']\nVALUE = 1\n",
        encoding="utf-8",
    )
    (project_root / "tests" / "app").mkdir(parents=True)
    (project_root / "tests" / "app" / "test_bootstrap.py").write_text(
        "def test_bootstrap():\n    assert True\n",
        encoding="utf-8",
    )

    qa_service = QAService()
    repository_check_config = qa_service.build_repository_config(
        command_working_directory=str(project_root),
        command_checks=(
            RepositoryCommandCheck(
                name="failing_command",
                command=(sys.executable, "-c", "raise SystemExit(1)"),
            ),
        ),
    )
    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=qa_service,
        codebase_root=project_root,
        workspace_root=None,
        patch_root=None,
        repository_check_config=repository_check_config,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=StubExecutor(),
    )

    assert executed.ready_for_gate_b is False
    assert executed.repository_qa_status == QAStatus.FAIL


def test_execute_foundation_keeps_mission_executing_when_blocked() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )

    assert executed.ready_for_gate_b is False
    assert executed.mission.phase == MissionPhase.EXECUTING
    assert len(executed.module_delivery_bundle_ids) == 1


def test_execute_foundation_translates_executor_protocol_failure_into_blocked_report() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    class BrokenExecutor:
        def execute(self, request):
            raise ExecutionError("executor returned invalid JSON")

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=BrokenExecutor(),
    )
    report = ExecutionReport.model_validate(
        workflow._artifact_store.get(executed.execution_report_ids[0]).artifact.content
    )

    assert executed.ready_for_gate_b is False
    assert executed.mission.phase == MissionPhase.EXECUTING
    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.ESCALATE
    assert report.blocked_reason == "executor returned invalid JSON"


def test_execute_foundation_passes_codebase_root_to_executor(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    captured_codebase_roots: list[str] = []

    class RecordingExecutor:
        def execute(self, request):
            captured_codebase_roots.append(request.codebase_root)
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"recorded execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("captured project root",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=tmp_path,
        workspace_root=None,
        patch_root=None,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=RecordingExecutor(),
    )

    assert captured_codebase_roots == [str(tmp_path), str(tmp_path)]


def test_execute_foundation_materializes_task_workspaces_when_configured(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src").mkdir(parents=True)
    (project_root / "src" / "service.py").write_text("print('hello')\n", encoding="utf-8")
    (project_root / ".codemesh").mkdir()
    (project_root / ".codemesh" / "state.json").write_text("{}", encoding="utf-8")

    captured_codebase_roots: list[str] = []

    class RecordingExecutor:
        def execute(self, request):
            captured_codebase_roots.append(request.codebase_root)
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("captured workspace root",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=RecordingExecutor(),
    )

    assert captured_codebase_roots == [
        str(workspace_root / planned.mission.mission_id / contract.task_id)
        for contract in planned.contracts
    ]
    first_workspace = workspace_root / planned.mission.mission_id / planned.contracts[0].task_id
    first_patch = patch_root / planned.mission.mission_id / f"{planned.contracts[0].task_id}.patch"
    assert first_patch.exists()
    assert not first_workspace.exists()


def test_execute_foundation_marks_retained_workspace_when_executor_blocks(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "shared").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "other").mkdir(parents=True)
    (project_root / "tests" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "__all__ = []\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "shared" / "__init__.py").write_text(
        "__all__ = []\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "other" / "__init__.py").write_text(
        "__all__ = []\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "app" / "PROCESS.md").write_text(
        "# PROCESS\n",
        encoding="utf-8",
    )
    (project_root / "src" / "codemesh" / "app" / "README.md").write_text(
        "# app\n",
        encoding="utf-8",
    )
    (project_root / "tests" / "app" / "test_app.py").write_text(
        "def test_app():\n    assert True\n",
        encoding="utf-8",
    )
    (project_root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual input required",
        ),
    )
    workspace_path = workspace_root / executed.mission.mission_id / planned.contracts[0].task_id
    metadata = read_task_workspace_record(workspace_path)

    assert workspace_path.exists()
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.RETAINED.value
    assert metadata["finalized_reason"] == "execution_blocked"
    assert (workspace_path / "src" / "codemesh" / "app" / "__init__.py").exists()
    assert (workspace_path / "src" / "codemesh" / "shared" / "__init__.py").exists()
    assert (workspace_path / "tests" / "app" / "test_app.py").exists()
    assert (workspace_path / "src" / "codemesh" / "app" / "PROCESS.md").exists()
    assert (workspace_path / "pyproject.toml").exists()
    assert not (workspace_path / "src" / "codemesh" / "other" / "__init__.py").exists()
    assert "src/codemesh/shared/" in metadata["visible_paths"]
    assert "tests/app/" in metadata["visible_paths"]
    assert "src/codemesh/app/PROCESS.md" in metadata["managed_paths"]


def test_execute_foundation_preserves_merge_blocked_workspace_state(
    tmp_path,
    monkeypatch,
) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "VALUE = 'before'\n",
        encoding="utf-8",
    )

    class WritingExecutor:
        def execute(self, request):
            target = (
                Path(request.codebase_root)
                / "src"
                / "codemesh"
                / "app"
                / "__init__.py"
            )
            target.write_text("VALUE = 'after'\n", encoding="utf-8")
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("mutated workspace file",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    def fake_merge_task_workspace(
        *,
        project_root,
        workspace_root,
        owned_paths,
        managed_paths=None,
    ):
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.GIT_MERGE_FAILED,
            detail="merge conflict",
        )
        raise WorkspaceMergeConflictError("merge conflict")

    monkeypatch.setattr(
        "codemesh.missions.workflow.merge_task_workspace",
        fake_merge_task_workspace,
    )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=WritingExecutor(),
    )
    workspace_path = workspace_root / executed.mission.mission_id / planned.contracts[0].task_id
    metadata = read_task_workspace_record(workspace_path)
    report = ExecutionReport.model_validate(
        workflow._artifact_store.get(executed.execution_report_ids[0]).artifact.content
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.blocked_reason == "merge conflict"
    assert metadata["lifecycle_status"] == WorkspaceLifecycleStatus.MERGE_BLOCKED.value
    assert metadata["merge_block_reason"] == WorkspaceMergeBlockReason.GIT_MERGE_FAILED.value


def test_execute_foundation_merges_owned_paths_back_to_project_root(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "VALUE = 'before'\n",
        encoding="utf-8",
    )

    class WritingExecutor:
        def execute(self, request):
            target = (
                Path(request.codebase_root)
                / "src"
                / "codemesh"
                / "app"
                / "__init__.py"
            )
            target.write_text("VALUE = 'after'\n", encoding="utf-8")
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("mutated workspace file",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=WritingExecutor(),
    )

    assert (project_root / "src" / "codemesh" / "app" / "__init__.py").read_text(
        encoding="utf-8"
    ) == "VALUE = 'after'\n"


def test_execute_foundation_cleans_successful_task_workspace_after_merge(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "VALUE = 'before'\n",
        encoding="utf-8",
    )

    class WritingExecutor:
        def execute(self, request):
            target = (
                Path(request.codebase_root)
                / "src"
                / "codemesh"
                / "app"
                / "__init__.py"
            )
            target.write_text("VALUE = 'after'\n", encoding="utf-8")
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("mutated workspace file",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )
    first_task_id = planned.contracts[0].task_id

    workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=WritingExecutor(),
    )

    assert not (workspace_root / planned.mission.mission_id / first_task_id).exists()


def test_execute_foundation_handles_workspace_merge_conflict_without_crashing(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    target = project_root / "src" / "codemesh" / "app" / "__init__.py"
    target.parent.mkdir(parents=True)
    target.write_text("VALUE = 'before'\n", encoding="utf-8")

    class DriftExecutor:
        def execute(self, request):
            workspace_target = (
                Path(request.codebase_root)
                / "src"
                / "codemesh"
                / "app"
                / "__init__.py"
            )
            workspace_target.write_text("VALUE = 'workspace'\n", encoding="utf-8")
            target.write_text("VALUE = 'project-drifted'\n", encoding="utf-8")
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("workspace mutated before merge",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts[:1],
        executor=DriftExecutor(),
    )
    report_id = f"{planned.mission.mission_id}:execution_report:{planned.contracts[0].task_id}"
    qa_id = f"{planned.mission.mission_id}:qa_report:{planned.contracts[0].task_id}"
    report_payload = artifact_store.get(report_id).artifact.content
    qa_payload = artifact_store.get(qa_id).artifact.content

    assert executed.ready_for_gate_b is False
    assert executed.mission.phase == MissionPhase.EXECUTING
    assert report_payload["status"] == "blocked"
    assert report_payload["retry_directive"] == "escalate"
    assert "merge into main blocked" in report_payload["summary"]
    assert "project root drifted" in report_payload["blocked_reason"]
    assert "workspace merge conflict" in " ".join(report_payload["decisions"])
    assert (
        "workspace merge into main requires manual resolution"
        in report_payload["unresolved_risks"]
    )
    assert qa_payload["status"] == "blocked"
    assert target.read_text(encoding="utf-8") == "VALUE = 'project-drifted'\n"


def test_execute_foundation_aborts_when_workspace_merge_conflict_policy_is_abort(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    target = project_root / "src" / "codemesh" / "app" / "__init__.py"
    target.parent.mkdir(parents=True)
    target.write_text("VALUE = 'before'\n", encoding="utf-8")

    class DriftExecutor:
        def execute(self, request):
            workspace_target = (
                Path(request.codebase_root)
                / "src"
                / "codemesh"
                / "app"
                / "__init__.py"
            )
            workspace_target.write_text("VALUE = 'workspace'\n", encoding="utf-8")
            target.write_text("VALUE = 'project-drifted'\n", encoding="utf-8")
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"workspace execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("workspace mutated before merge",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )
    abort_contract = planned.contracts[0].model_copy(
        update={
            "merge_policy": planned.contracts[0].merge_policy.model_copy(
                update={"conflict_policy": MergeConflictPolicy.ABORT}
            )
        }
    )

    executed = workflow.execute_foundation(
        planned.mission,
        contracts=(abort_contract,),
        executor=DriftExecutor(),
    )
    report_id = f"{planned.mission.mission_id}:execution_report:{abort_contract.task_id}"
    qa_id = f"{planned.mission.mission_id}:qa_report:{abort_contract.task_id}"
    report_payload = artifact_store.get(report_id).artifact.content
    qa_payload = artifact_store.get(qa_id).artifact.content

    assert executed.ready_for_gate_b is False
    assert executed.mission.phase == MissionPhase.EXECUTING
    assert report_payload["status"] == "failed"
    assert report_payload["retry_directive"] == "abort"
    assert "merge into main aborted" in report_payload["summary"]
    assert qa_payload["status"] == "fail"
    assert target.read_text(encoding="utf-8") == "VALUE = 'project-drifted'\n"


def test_execute_foundation_can_skip_workspace_when_merge_policy_disables_it(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src").mkdir(parents=True)
    (project_root / "src" / "service.py").write_text("print('hello')\n", encoding="utf-8")

    captured_codebase_roots: list[str] = []

    class RecordingExecutor:
        def execute(self, request):
            captured_codebase_roots.append(request.codebase_root)
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"project-root execution for {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("captured project root without isolated workspace",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        module="app",
        goal="bootstrap app module",
        acceptance_criteria=("tests pass",),
    )
    relaxed_contracts = tuple(
        contract.model_copy(
            update={
                "merge_policy": contract.merge_policy.model_copy(
                    update={"requires_isolated_workspace": False}
                )
            }
        )
        for contract in planned.contracts
    )

    workflow.execute_foundation(
        planned.mission,
        contracts=relaxed_contracts,
        executor=RecordingExecutor(),
    )

    assert captured_codebase_roots == [str(project_root), str(project_root)]
    assert not (workspace_root / planned.mission.mission_id).exists()


def test_plan_foundation_preserves_contract_module_order_for_multiple_modules() -> None:
    mission_service, mission = _approved_planning_mission()
    workflow = build_workflow(mission_service)

    summary = workflow.plan_foundation(
        mission,
        modules=("app", "api"),
        goal="bootstrap service modules",
        acceptance_criteria=("tests pass",),
    )

    assert len(summary.task_contract_ids) == 4
    assert [contract.module for contract in summary.contracts] == ["app", "app", "api", "api"]


def test_execute_foundation_blocks_branch_dependents_until_composed_pass() -> None:
    artifact_store = ArtifactStore()
    mission_service, mission = _approved_planning_mission()
    workflow = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=".",
        workspace_root=None,
        patch_root=None,
    )
    tree = TaskTree(
        nodes=(
            TaskNode(
                task_id="T-1",
                name="bootstrap app",
                node_type=TaskNodeType.LEAF,
            ),
            TaskNode(
                task_id="T-2",
                name="verify app",
                node_type=TaskNodeType.LEAF,
                depends_on=("T-1",),
            ),
            TaskNode(
                task_id="B-1",
                name="app branch",
                node_type=TaskNodeType.BRANCH,
                children=("T-1", "T-2"),
                branch_acceptance=BranchAcceptance(
                    scope=("src/codemesh/app/",),
                    acceptance_checks=("PYTHONPATH=src .venv/bin/pytest tests/app -q",),
                ),
            ),
            TaskNode(
                task_id="T-3",
                name="integration depends on branch",
                node_type=TaskNodeType.LEAF,
                depends_on=("B-1",),
            ),
        )
    )
    task_tree_artifact_id = f"{mission.mission_id}:task_tree"
    workflow._put_artifact(task_tree_artifact_id, "task_tree", tree.model_dump(), "planner")
    mission = mission_service.attach_artifact(mission, task_tree_artifact_id)
    contracts = (
        _manual_contract("T-1", module="app"),
        _manual_contract("T-2", module="app_tests", depends_on=("T-1",)),
        _manual_contract("T-3", module="integration", depends_on=("B-1",)),
    )
    executed_task_ids: list[str] = []

    class SelectiveExecutor:
        def execute(self, request):
            executed_task_ids.append(request.task_id)
            if request.task_id == "T-2":
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.BLOCKED,
                    summary="verification needs manual input",
                    tests_run=request.contract.tests,
                    decisions=("verification blocked",),
                    retry_directive=RetryDirective.ESCALATE,
                    blocked_reason="manual verification required",
                )
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"completed {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("executor completed task",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    summary = workflow.execute_foundation(
        mission,
        contracts=contracts,
        executor=SelectiveExecutor(),
    )
    branch_report = artifact_store.get(
        f"{mission.mission_id}:branch_acceptance_report:B-1"
    ).artifact.content
    downstream_report = artifact_store.get(
        f"{mission.mission_id}:execution_report:T-3"
    ).artifact.content

    assert executed_task_ids == ["T-1", "T-2"]
    assert summary.ready_for_gate_b is False
    assert branch_report["status"] == "blocked"
    assert downstream_report["status"] == "blocked"
    assert "B-1" in downstream_report["blocked_reason"]


def test_execute_foundation_runs_branch_verify_commands_before_gate_b(tmp_path) -> None:
    artifact_store = ArtifactStore()
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    project_root.mkdir()
    workflow = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=None,
        patch_root=None,
    )
    verify_command = (
        f"{shlex.quote(sys.executable)} -c "
        "\"import pathlib,sys; "
        "sys.exit(1 if not pathlib.Path('branch-ok.txt').exists() else 0)\""
    )
    tree = TaskTree(
        nodes=(
            TaskNode(
                task_id="T-1",
                name="bootstrap app",
                node_type=TaskNodeType.LEAF,
            ),
            TaskNode(
                task_id="B-1",
                name="app branch",
                node_type=TaskNodeType.BRANCH,
                children=("T-1",),
                branch_acceptance=BranchAcceptance(
                    scope=("src/app/",),
                    acceptance_checks=(verify_command,),
                ),
            ),
        )
    )
    task_tree_artifact_id = f"{mission.mission_id}:task_tree"
    workflow._put_artifact(task_tree_artifact_id, "task_tree", tree.model_dump(), "planner")
    mission = mission_service.attach_artifact(mission, task_tree_artifact_id)
    (project_root / "branch-ok.txt").write_text("ok\n", encoding="utf-8")
    contracts = (_manual_contract("T-1", module="app"),)

    class SuccessExecutor:
        def execute(self, request):
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"completed {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("executor completed task",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    summary = workflow.execute_foundation(
        mission,
        contracts=contracts,
        executor=SuccessExecutor(),
    )
    branch_report = artifact_store.get(
        f"{mission.mission_id}:branch_acceptance_report:B-1"
    ).artifact.content

    assert summary.ready_for_gate_b is True
    assert branch_report["status"] == "pass"
    assert branch_report["checks"][0]["command"][0] == sys.executable
    assert branch_report["checks"][0]["working_directory"] == str(project_root.resolve())


def test_execute_foundation_runs_branch_acceptance_in_codebase_root(
    tmp_path: Path,
) -> None:
    artifact_store = ArtifactStore()
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "tests" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "app" / "__init__.py").write_text(
        "__all__ = []\n",
        encoding="utf-8",
    )
    (project_root / "tests" / "app" / "test_smoke.py").write_text(
        "def test_smoke():\n    assert True\n",
        encoding="utf-8",
    )
    (project_root / "branch.ok").write_text("ready\n", encoding="utf-8")
    script_path = project_root / "branch_check.py"
    script_path.write_text(
        (
            "from pathlib import Path\n"
            "raise SystemExit(0 if Path('branch.ok').exists() else 1)\n"
        ),
        encoding="utf-8",
    )

    workflow = MissionWorkflowService(
        artifact_store=artifact_store,
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=None,
        patch_root=None,
    )
    tree = TaskTree(
        nodes=(
            TaskNode(
                task_id="T-1",
                name="bootstrap app",
                node_type=TaskNodeType.LEAF,
            ),
            TaskNode(
                task_id="T-2",
                name="verify app",
                node_type=TaskNodeType.LEAF,
                depends_on=("T-1",),
            ),
            TaskNode(
                task_id="B-1",
                name="app branch",
                node_type=TaskNodeType.BRANCH,
                children=("T-1", "T-2"),
                branch_acceptance=BranchAcceptance(
                    scope=("src/codemesh/app/", "tests/app/"),
                    acceptance_checks=(
                        f"{shlex.quote(sys.executable)} {shlex.quote(str(script_path))}",
                    ),
                ),
            ),
        )
    )
    task_tree_artifact_id = f"{mission.mission_id}:task_tree"
    workflow._put_artifact(task_tree_artifact_id, "task_tree", tree.model_dump(), "planner")
    mission = mission_service.attach_artifact(mission, task_tree_artifact_id)
    contracts = (
        _manual_contract("T-1", module="app"),
        _manual_contract("T-2", module="app", depends_on=("T-1",)),
    )

    class SuccessfulExecutor:
        def execute(self, request):
            return ExecutionReport(
                task_id=request.task_id,
                mode=request.mode,
                status=ExecutionStatus.SUCCEEDED,
                summary=f"completed {request.task_id}",
                changed_files=request.contract.filesystem_scope.owned_paths,
                tests_run=request.contract.tests,
                decisions=("executor completed task",),
                docs_updated=(request.contract.execution_protocol.process_doc_path,),
            )

    summary = workflow.execute_foundation(
        mission,
        contracts=contracts,
        executor=SuccessfulExecutor(),
    )
    branch_report = artifact_store.get(
        f"{mission.mission_id}:branch_acceptance_report:B-1"
    ).artifact.content

    assert summary.ready_for_gate_b is True
    assert branch_report["status"] == "pass"
    assert branch_report["checks"][0]["working_directory"] == project_root.as_posix()
    assert branch_report["checks"][0]["exit_code"] == 0


def test_execute_foundation_runs_independent_workspace_tasks_in_parallel(tmp_path) -> None:
    mission_service, mission = _approved_planning_mission()
    project_root = tmp_path / "project"
    workspace_root = tmp_path / ".codemesh" / "workspaces"
    patch_root = tmp_path / ".codemesh" / "patches"
    (project_root / "src" / "codemesh" / "app").mkdir(parents=True)
    (project_root / "src" / "codemesh" / "api").mkdir(parents=True)
    workflow = MissionWorkflowService(
        artifact_store=ArtifactStore(),
        mission_service=mission_service,
        planning_service=PlanningService(),
        execution_service=ExecutionService(),
        qa_service=QAService(),
        codebase_root=project_root,
        workspace_root=workspace_root,
        patch_root=patch_root,
    )
    planned = workflow.plan_foundation(
        mission,
        modules=("app", "api"),
        goal="bootstrap app and api modules",
        acceptance_criteria=("tests pass",),
    )
    active_calls = 0
    peak_calls = 0
    lock = threading.Lock()

    class SlowExecutor:
        def execute(self, request):
            nonlocal active_calls, peak_calls
            with lock:
                active_calls += 1
                peak_calls = max(peak_calls, active_calls)
            try:
                time.sleep(0.05)
                return ExecutionReport(
                    task_id=request.task_id,
                    mode=request.mode,
                    status=ExecutionStatus.SUCCEEDED,
                    summary=f"completed {request.task_id}",
                    changed_files=request.contract.filesystem_scope.owned_paths,
                    tests_run=request.contract.tests,
                    decisions=("executor completed task",),
                    docs_updated=(request.contract.execution_protocol.process_doc_path,),
                )
            finally:
                with lock:
                    active_calls -= 1

    summary = workflow.execute_foundation(
        planned.mission,
        contracts=planned.contracts,
        executor=SlowExecutor(),
    )

    assert summary.ready_for_gate_b is True
    assert peak_calls >= 2
