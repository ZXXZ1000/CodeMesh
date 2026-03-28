from pathlib import Path

from codemesh.app import CodeMeshRuntime, build_runtime
from codemesh.execution import CodexCliExecutor, CommandCodexExecutor


def test_build_runtime_wires_core_services() -> None:
    runtime = build_runtime()

    assert isinstance(runtime, CodeMeshRuntime)
    assert runtime.artifact_store.exists("missing") is False
    assert runtime.decision_service is not None
    assert runtime.execution_service is not None
    assert runtime.gate_service is not None
    assert runtime.governance_service is not None
    assert runtime.mission_control_service is not None
    assert runtime.mission_service is not None
    assert runtime.mission_orchestrator is not None
    assert runtime.mission_pipeline is not None
    assert runtime.observability_store is not None
    assert runtime.planning_service is not None
    assert runtime.project_root == Path.cwd().resolve()
    assert runtime.patch_root is None
    assert runtime.qa_service is not None
    assert runtime.state_root is None
    assert runtime.workspace_root is None
    assert runtime.workflow_service is not None


def test_build_runtime_accepts_explicit_project_root_and_state_root(tmp_path) -> None:
    project_root = tmp_path / "workspace"
    state_root = tmp_path / "state"
    project_root.mkdir()

    runtime = build_runtime(project_root=project_root, state_root=state_root)

    assert runtime.project_root == project_root.resolve()
    assert runtime.patch_root == (state_root / "patches").resolve()
    assert runtime.state_root == state_root.resolve()
    assert runtime.workspace_root == (state_root / "workspaces").resolve()


def test_build_runtime_builds_command_executor_when_command_is_provided(tmp_path) -> None:
    project_root = tmp_path / "workspace"
    project_root.mkdir()

    runtime = build_runtime(
        project_root=project_root,
        executor_command=("echo", "noop"),
    )

    assert isinstance(runtime.default_executor, CommandCodexExecutor)


def test_build_runtime_can_build_codex_cli_executor_protocol(tmp_path) -> None:
    project_root = tmp_path / "workspace"
    project_root.mkdir()

    runtime = build_runtime(
        project_root=project_root,
        executor_command=("echo", "noop"),
        executor_protocol="codemesh_v1",
    )

    assert isinstance(runtime.default_executor, CodexCliExecutor)
