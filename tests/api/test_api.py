from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from codemesh.api import create_app
from tests.api.test_app import FakeMissionService, FakeRuntime


@dataclass(frozen=True)
class ApiSmokeCase:
    method: str
    path_template: str
    path: str
    params: dict[str, str] | None = None
    json: dict[str, object] | None = None
    headers: dict[str, str] | None = None
    expected_status: int = 200
    stream: bool = False
    expected_stream_line: str | None = None


SMOKE_CASES: tuple[ApiSmokeCase, ...] = (
    ApiSmokeCase("GET", "/health", "/health"),
    ApiSmokeCase("GET", "/meta/public-api", "/meta/public-api"),
    ApiSmokeCase("GET", "/meta/organization-blueprint", "/meta/organization-blueprint"),
    ApiSmokeCase(
        "POST",
        "/api/v1/missions",
        "/api/v1/missions",
        json={"requirement": "Build a user service"},
        expected_status=201,
    ),
    ApiSmokeCase("GET", "/api/v1/missions", "/api/v1/missions"),
    ApiSmokeCase("GET", "/api/v1/missions/{mission_id}", "/api/v1/missions/mission-001"),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/stages",
        "/api/v1/missions/mission-001/stages",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/stages/stream",
        "/api/v1/missions/mission-001/stages/stream",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: observation:stages",
    ),
    ApiSmokeCase("GET", "/api/v1/approvals", "/api/v1/approvals"),
    ApiSmokeCase(
        "GET",
        "/api/v1/approvals/{approval_id}",
        "/api/v1/approvals/mission-001:gate_a",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/artifact-library",
        "/api/v1/missions/mission-001/artifact-library",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/artifact-library/stream",
        "/api/v1/missions/mission-001/artifact-library/stream",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: observation:artifact-library",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/artifacts/{artifact_id}",
        "/api/v1/artifacts/product_document:mission-001:rev:1",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/artifacts/{artifact_id}/versions",
        "/api/v1/artifacts/product_document:mission-001:rev:1/versions",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/artifacts/{artifact_id}/export",
        "/api/v1/artifacts/gate_a_review_markdown:mission-001/export",
        params={"format": "markdown"},
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/artifacts/{artifact_id}/diff",
        "/api/v1/artifacts/product_document:mission-001:rev:1/diff",
    ),
    ApiSmokeCase(
        "DELETE",
        "/api/v1/missions/{mission_id}",
        "/api/v1/missions/mission-001",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/gates/{gate_name}",
        "/api/v1/missions/mission-001/gates/gate_a",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/gates/{gate_name}/markdown",
        "/api/v1/missions/mission-001/gates/gate_a/markdown",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/gates",
        "/api/v1/missions/mission-001/gates",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/snapshot",
        "/api/v1/missions/mission-001/snapshot",
    ),
    ApiSmokeCase(
        "POST",
        "/api/v1/missions/{mission_id}/gates/{gate_name}/decision",
        "/api/v1/missions/mission-001/gates/gate_a/decision",
        json={"action": "approve"},
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/brief",
        "/api/v1/missions/mission-001/brief",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/goal-brief",
        "/api/v1/missions/mission-001/goal-brief",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/product-document",
        "/api/v1/missions/mission-001/product-document",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/architecture-document",
        "/api/v1/missions/mission-001/architecture-document",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/product-execution-mapping",
        "/api/v1/missions/mission-001/product-execution-mapping",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/cards",
        "/api/v1/missions/mission-001/cards",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/option-memo",
        "/api/v1/missions/mission-001/option-memo",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/acceptance",
        "/api/v1/missions/mission-001/acceptance",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/governance",
        "/api/v1/missions/mission-001/governance",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/decision-log",
        "/api/v1/missions/mission-001/decision-log",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/failure-registry",
        "/api/v1/missions/mission-001/failure-registry",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/proposals",
        "/api/v1/missions/mission-001/proposals",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/artifacts",
        "/api/v1/missions/mission-001/artifacts",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/task-tree",
        "/api/v1/missions/mission-001/task-tree",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/task-contracts",
        "/api/v1/missions/mission-001/task-contracts",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/tasks/{task_id}",
        "/api/v1/missions/mission-001/tasks/T-1",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/execution-reports",
        "/api/v1/missions/mission-001/execution-reports",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/qa-reports",
        "/api/v1/missions/mission-001/qa-reports",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/branch-acceptance-reports",
        "/api/v1/missions/mission-001/branch-acceptance-reports",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/module-delivery-bundles",
        "/api/v1/missions/mission-001/module-delivery-bundles",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/repository-qa-report",
        "/api/v1/missions/mission-001/repository-qa-report",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/task-interventions",
        "/api/v1/missions/mission-001/task-interventions",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/upward-review-chain",
        "/api/v1/missions/mission-001/upward-review-chain",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/runtime-health",
        "/api/v1/missions/mission-001/runtime-health",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/execution",
        "/api/v1/missions/mission-001/execution",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/execution/stream",
        "/api/v1/missions/mission-001/execution/stream",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: observation:execution",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/integrity",
        "/api/v1/missions/mission-001/integrity",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/integrity/stream",
        "/api/v1/missions/mission-001/integrity/stream",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: observation:integrity",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/reviews",
        "/api/v1/missions/mission-001/reviews",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/reviews/stream",
        "/api/v1/missions/mission-001/reviews/stream",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: observation:reviews",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/strategic-validation",
        "/api/v1/missions/mission-001/strategic-validation",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/runtime-layout",
        "/api/v1/missions/mission-001/runtime-layout",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/operations",
        "/api/v1/missions/mission-001/operations",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/operations/summary",
        "/api/v1/missions/mission-001/operations/summary",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/operations/diagnosis",
        "/api/v1/missions/mission-001/operations/diagnosis",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/operations/traces",
        "/api/v1/missions/mission-001/operations/traces",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/operations/traces/{trace_id}",
        "/api/v1/missions/mission-001/operations/traces/trace-1",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/workspaces",
        "/api/v1/missions/mission-001/workspaces",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/workspaces/{task_id}",
        "/api/v1/missions/mission-001/workspaces/T-1",
    ),
    ApiSmokeCase(
        "POST",
        "/api/v1/missions/{mission_id}/workspaces/{task_id}/recover",
        "/api/v1/missions/mission-001/workspaces/T-3/recover",
        json={"action": "retry"},
    ),
    ApiSmokeCase(
        "POST",
        "/api/v1/missions/{mission_id}/tasks/{task_id}/intervene",
        "/api/v1/missions/mission-001/tasks/T-3/intervene",
        json={"action": "retry_with_guidance", "guidance": "Tighten the contract"},
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/patches/{task_id}",
        "/api/v1/missions/mission-001/patches/T-1",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/codebase",
        "/api/v1/missions/mission-001/codebase",
        params={"path": "."},
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/diff",
        "/api/v1/missions/mission-001/diff",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/timeline",
        "/api/v1/missions/mission-001/timeline",
    ),
    ApiSmokeCase(
        "GET",
        "/api/v1/missions/{mission_id}/events",
        "/api/v1/missions/mission-001/events",
        params={"once": "true"},
        stream=True,
        expected_stream_line="event: mission:created",
    ),
    ApiSmokeCase(
        "POST",
        "/api/v1/missions/{mission_id}/proposals/{proposal_id}/decision",
        "/api/v1/missions/mission-001/proposals/proposal-001/decision",
        json={"action": "approve"},
    ),
)


def _build_project_root(tmp_path: Path) -> Path:
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "README.md").write_text("# demo\n", encoding="utf-8")
    src_dir = project_root / "src"
    src_dir.mkdir()
    (src_dir / "app.py").write_text("print('demo')\n", encoding="utf-8")
    return project_root


def _build_client(tmp_path: Path) -> TestClient:
    project_root = _build_project_root(tmp_path)
    runtime = FakeRuntime(FakeMissionService(), project_root=project_root)
    return TestClient(create_app(runtime=runtime))


def _public_route_set() -> set[tuple[str, str]]:
    app = create_app(runtime=FakeRuntime(FakeMissionService()))
    prefixes = ("/health", "/meta/", "/api/v1/")
    routes: set[tuple[str, str]] = set()
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith(prefixes):
            continue
        for method in route.methods:
            if method in {"HEAD", "OPTIONS"}:
                continue
            routes.add((method, route.path))
    return routes


def _smoke_case_set() -> set[tuple[str, str]]:
    return {(case.method, case.path_template) for case in SMOKE_CASES}


def test_every_public_api_route_has_a_smoke_case() -> None:
    assert _public_route_set() == _smoke_case_set()


@pytest.mark.parametrize("case", SMOKE_CASES, ids=lambda case: f"{case.method} {case.path}")
def test_every_public_api_route_returns_a_real_response(
    tmp_path: Path,
    case: ApiSmokeCase,
) -> None:
    client = _build_client(tmp_path)

    if case.stream:
        response = client.request(
            case.method,
            case.path,
            params=case.params,
            headers=case.headers,
        )
        assert response.status_code == case.expected_status
        assert response.headers["content-type"].startswith("text/event-stream")
        expected_line = case.expected_stream_line
        assert expected_line is not None
        assert expected_line in response.text
        return

    response = client.request(
        case.method,
        case.path,
        params=case.params,
        headers=case.headers,
        json=case.json,
    )
    assert response.status_code == case.expected_status
    payload = response.json()
    assert payload is not None
