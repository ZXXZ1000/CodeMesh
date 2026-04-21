from __future__ import annotations

from fastapi.testclient import TestClient

from codemesh.api import create_app
from tests.api.test_app import FakeMissionService, FakeRuntime


def test_stage_statuses_endpoint_returns_frontend_stage_rail() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/stages")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mission_id"] == "mission-001"
    assert [item["stage"] for item in payload["stages"]] == [
        "S0",
        "S1",
        "S2",
        "S3",
        "S4",
        "S5",
    ]
    assert payload["stages"][1]["status"] == "completed"
    assert payload["stages"][5]["status"] == "completed"


def test_approvals_endpoints_return_pending_gate_summary_and_detail() -> None:
    service = FakeMissionService()
    client = TestClient(create_app(runtime=FakeRuntime(service)))

    create_response = client.post(
        "/api/v1/missions",
        json={"requirement": "Build a user service", "module": "api"},
    )
    mission_id = create_response.json()["mission_id"]

    approvals_response = client.get("/api/v1/approvals", params={"status": "pending"})
    approval_response = client.get(f"/api/v1/approvals/{mission_id}:gate_a")

    assert approvals_response.status_code == 200
    approvals_payload = approvals_response.json()["items"]
    assert approvals_payload[0]["approval_id"] == f"{mission_id}:gate_a"
    assert approvals_payload[0]["type"] == "product_document_approval"
    assert approval_response.status_code == 200
    detail_payload = approval_response.json()
    assert detail_payload["status"] == "pending"
    assert detail_payload["artifact_type"] == "product_document"
    assert detail_payload["allowed_decisions"] == ["approve", "revise", "reject"]
    assert detail_payload["checklist"][0]["key"] == "product_narrative"


def test_execution_summary_endpoint_returns_frontend_counts() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/execution")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mission_id"] == "mission-001"
    assert payload["status"] == "completed"
    assert payload["total_tasks"] == 1
    assert payload["completed"] == 1
    assert payload["current_tasks"] == []


def test_integrity_summary_endpoint_returns_stable_badge_payload() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/integrity")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mission_id"] == "mission-001"
    assert payload["status"] == "warning"
    assert payload["runtime_health_severity"] == "warning"
    assert payload["configured_executor_kind"] == "external_command"
    assert payload["real_ai_required"] is True


def test_artifact_library_and_detail_endpoints_return_frontend_read_models() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    library_response = client.get("/api/v1/missions/mission-001/artifact-library")
    detail_response = client.get("/api/v1/artifacts/product_document:mission-001:rev:1")
    versions_response = client.get(
        "/api/v1/artifacts/product_document:mission-001:rev:1/versions"
    )
    export_response = client.get(
        "/api/v1/artifacts/gate_a_review_markdown:mission-001/export",
        params={"format": "markdown"},
    )
    diff_response = client.get(
        "/api/v1/artifacts/product_document:mission-001:rev:1/diff"
    )

    assert library_response.status_code == 200
    library_payload = library_response.json()
    assert library_payload["mission_id"] == "mission-001"
    assert library_payload["items"][0]["artifact_id"] == "product_document:mission-001"
    assert any(item["status"] == "current" for item in library_payload["items"])

    assert detail_response.status_code == 200
    detail_payload = detail_response.json()
    assert detail_payload["artifact_id"] == "product_document:mission-001:rev:1"
    assert detail_payload["lineage_version"] == 2
    assert detail_payload["current"] is True

    assert versions_response.status_code == 200
    versions_payload = versions_response.json()
    assert versions_payload["lineage_id"] == "product_document:mission-001"
    assert [item["lineage_version"] for item in versions_payload["versions"]] == [1, 2]

    assert export_response.status_code == 200
    export_payload = export_response.json()
    assert export_payload["media_type"] == "text/markdown"
    assert "# Gate A Review" in export_payload["content"]

    assert diff_response.status_code == 200
    diff_payload = diff_response.json()
    assert diff_payload["from_version"] == 1
    assert diff_payload["to_version"] == 2
    assert "recommended_modules" in diff_payload["diff"]


def test_review_and_strategic_validation_endpoints_return_summary_payloads() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    reviews_response = client.get("/api/v1/missions/mission-001/reviews")
    strategic_response = client.get("/api/v1/missions/mission-001/strategic-validation")

    assert reviews_response.status_code == 200
    reviews_payload = reviews_response.json()
    assert reviews_payload["mission_id"] == "mission-001"
    assert reviews_payload["status"] == "blocked"
    assert reviews_payload["final_decision"] == "blocked"
    assert reviews_payload["items"][-1]["type"] == "governance"

    assert strategic_response.status_code == 200
    strategic_payload = strategic_response.json()
    assert strategic_payload["mission_id"] == "mission-001"
    assert strategic_payload["status"] == "blocked"
    assert strategic_payload["verification_summary"]["all_task_contracts_satisfied"] is True
    assert strategic_payload["validation_summary"]["matches_architecture_document"] is True
