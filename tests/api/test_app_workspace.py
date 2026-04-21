from __future__ import annotations

import subprocess

from fastapi.testclient import TestClient

from codemesh.api import create_app
from tests.api.test_app import FakeMissionService, FakeRuntime


def test_codebase_endpoint_returns_directory_and_file_views(tmp_path) -> None:
    project_root = tmp_path / "project"
    source_dir = project_root / "src"
    source_dir.mkdir(parents=True)
    entry_file = source_dir / "app.py"
    entry_file.write_text("print('hello')\n", encoding="utf-8")
    client = TestClient(
        create_app(runtime=FakeRuntime(FakeMissionService(), project_root=project_root))
    )

    directory_response = client.get(
        "/api/v1/missions/mission-001/codebase",
        params={"path": "src"},
    )
    file_response = client.get(
        "/api/v1/missions/mission-001/codebase",
        params={"path": "src/app.py"},
    )

    assert directory_response.status_code == 200
    directory_payload = directory_response.json()["payload"]
    assert directory_payload["kind"] == "directory"
    assert directory_payload["path"] == "src"
    assert directory_payload["entries"][0]["name"] == "app.py"
    assert file_response.status_code == 200
    file_payload = file_response.json()["payload"]
    assert file_payload["kind"] == "file"
    assert file_payload["path"] == "src/app.py"
    assert file_payload["content"] == "print('hello')\n"


def test_codebase_endpoint_rejects_path_escape(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir(parents=True)
    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("secret\n", encoding="utf-8")
    client = TestClient(
        create_app(runtime=FakeRuntime(FakeMissionService(), project_root=project_root))
    )

    response = client.get(
        "/api/v1/missions/mission-001/codebase",
        params={"path": "../outside.txt"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "requested path escapes project_root"


def test_diff_endpoint_returns_task_patch_or_unavailable_git_diff(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir(parents=True)
    client = TestClient(
        create_app(runtime=FakeRuntime(FakeMissionService(), project_root=project_root))
    )

    patch_response = client.get(
        "/api/v1/missions/mission-001/diff",
        params={"task_id": "T-1"},
    )
    unavailable_response = client.get("/api/v1/missions/mission-001/diff")

    assert patch_response.status_code == 200
    patch_payload = patch_response.json()["payload"]
    assert patch_payload["task_id"] == "T-1"
    assert patch_payload["patch_path"].endswith("mission-001/T-1.patch")
    assert unavailable_response.status_code == 200
    unavailable_payload = unavailable_response.json()["payload"]
    assert unavailable_payload["kind"] == "unavailable"
    assert unavailable_payload["reason"] == "project_root is not a git repository"


def test_workspace_recover_endpoint_returns_recovered_workspace_payload() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/workspaces/T-3/recover",
        json={
            "action": "retry",
            "comments": "retry after fixing scope drift",
            "decided_by": "human_reviewer",
        },
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-3"
    assert payload["lifecycle_status"] == "active"
    assert payload["recommended_action"] == "open_workspace"
    assert payload["recovery_hint"] == "workspace was reopened for retry from preserved context"
    assert payload["metadata"]["recovery_comments"] == "retry after fixing scope drift"
    assert payload["metadata"]["recovered_by"] == "human_reviewer"


def test_task_intervene_endpoint_supports_retry_with_guidance() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/tasks/T-3/intervene",
        json={
            "action": "retry_with_guidance",
            "guidance": "retry after tightening owned_paths",
            "decided_by": "human_reviewer",
        },
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-3"
    assert payload["action"] == "retry_with_guidance"
    assert payload["guidance"] == "retry after tightening owned_paths"
    assert payload["workspace"]["lifecycle_status"] == "active"
    assert payload["workspace"]["metadata"]["recovery_comments"] == (
        "retry after tightening owned_paths"
    )
    assert payload["intervention"]["action"] == "retry_with_guidance"


def test_task_intervene_endpoint_rejects_manual_fix_for_now() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/tasks/T-3/intervene",
        json={"action": "manual_fix"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "manual_fix requires non-empty patch_content"


def test_task_intervene_endpoint_applies_manual_fix_patch_in_git_project(tmp_path) -> None:
    project_root = tmp_path / "project"
    project_root.mkdir()
    target_file = project_root / "hello.txt"
    target_file.write_text("before\n", encoding="utf-8")
    subprocess.run(("git", "init"), cwd=project_root, check=True, capture_output=True)
    patch_content = (
        "--- a/hello.txt\n"
        "+++ b/hello.txt\n"
        "@@ -1 +1 @@\n"
        "-before\n"
        "+after\n"
    )
    client = TestClient(
        create_app(runtime=FakeRuntime(FakeMissionService(), project_root=project_root))
    )

    response = client.post(
        "/api/v1/missions/mission-001/tasks/T-3/intervene",
        json={"action": "manual_fix", "patch_content": patch_content},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["result"] == "patch_applied"
    assert payload["task_id"] == "T-3"
    assert target_file.read_text(encoding="utf-8") == "after\n"


def test_task_intervene_endpoint_supports_skip_with_cleanup_recovery() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/tasks/T-4/intervene",
        json={
            "action": "skip",
            "guidance": "skip this task and continue",
            "decided_by": "human_reviewer",
        },
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-4"
    assert payload["action"] == "skip"
    assert payload["result"] == "task_skipped"
    assert payload["workspace"]["lifecycle_status"] == "cleaned"
    assert payload["workspace"]["metadata"]["recovery_comments"] == "skip this task and continue"
    assert payload["workspace"]["metadata"]["recovered_by"] == "human_reviewer"
    assert payload["intervention"]["action"] == "skip"
    assert payload["intervention"]["waived_task_ids"] == ["T-4"]
    assert payload["intervention"]["blocked_task_ids"] == []


def test_task_intervene_endpoint_supports_abort_branch_with_cleanup_recovery() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/tasks/T-4/intervene",
        json={
            "action": "abort_branch",
            "guidance": "abort this branch after review",
        },
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-4"
    assert payload["action"] == "abort_branch"
    assert payload["result"] == "branch_abort_recorded"
    assert payload["workspace"]["lifecycle_status"] == "cleaned"
    assert payload["workspace"]["metadata"]["recovery_comments"] == "abort this branch after review"
    assert payload["intervention"]["action"] == "abort_branch"
    assert payload["intervention"]["branch_task_id"] == "B-1"
    assert payload["intervention"]["blocked_task_ids"] == ["T-5"]


def test_workspace_recover_endpoint_supports_cleanup_action() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/workspaces/T-4/recover",
        json={"action": "cleanup"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-4"
    assert payload["lifecycle_status"] == "cleaned"
    assert payload["recommended_action"] == "retry_to_recreate"
    assert payload["recovery_hint"] == "workspace has been cleaned after review"


def test_workspace_recover_endpoint_rejects_invalid_action() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/workspaces/T-3/recover",
        json={"action": "rebuild"},
    )

    assert response.status_code == 422
    assert (
        "workspace recovery action must be one of: retry, cleanup"
        in response.json()["detail"][0]["msg"]
    )


def test_workspace_recover_endpoint_returns_conflict_for_unrecoverable_state() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/workspaces/T-2/recover",
        json={"action": "retry"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "workspace 'T-2' is not recoverable via retry"


def test_workspace_recover_endpoint_returns_not_found_for_unknown_task() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/workspaces/T-99/recover",
        json={"action": "cleanup"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "workspace 'T-99' not found"
