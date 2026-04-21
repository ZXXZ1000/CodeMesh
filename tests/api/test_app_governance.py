from __future__ import annotations

from fastapi.testclient import TestClient

from codemesh.api import create_app
from tests.api.test_app import FakeMissionService, FakeRuntime


def test_operations_endpoint_supports_filters() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get(
        "/api/v1/missions/mission-001/operations",
        params={"task_id": "T-1", "module": "qa", "status_filter": "succeeded"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert len(payload) == 1
    assert payload[0]["event"] == "qa.task.evaluate"


def test_operations_summary_endpoint_supports_trace_filter() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get(
        "/api/v1/missions/mission-001/operations/summary",
        params={"trace_id": "trace-1", "module": "execution"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["total_count"] == 1
    assert payload["module_summaries"][0]["module"] == "execution"


def test_operations_summary_endpoint_supports_filters() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get(
        "/api/v1/missions/mission-001/operations/summary",
        params={"module": "qa"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["total_count"] == 1
    assert payload["succeeded_count"] == 1
    assert payload["module_summaries"][0]["module"] == "qa"


def test_operations_diagnosis_endpoint_supports_filters() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get(
        "/api/v1/missions/mission-001/operations/diagnosis",
        params={"module": "qa"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["severity"] == "healthy"
    assert payload["recommended_surface"] == "timeline"
    assert payload["latest_failure_event"] is None
    assert payload["primary_inspect_selector"] == "timeline"


def test_operation_traces_endpoint_supports_module_filter() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get(
        "/api/v1/missions/mission-001/operations/traces",
        params={"module": "execution"},
    )

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert len(payload) == 1
    assert payload[0]["trace_id"] == "trace-1"
    assert payload[0]["module_summaries"][0]["module"] == "execution"


def test_operation_trace_tree_endpoint_returns_span_tree() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/operations/traces/trace-1")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["trace_id"] == "trace-1"
    assert payload["spans"][0]["span_id"] == "span-1"
    assert payload["spans"][0]["child_span_ids"] == ["span-2"]


def test_gate_packet_endpoint_returns_unified_review_package() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates/gate_a")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["gate"] == "gate_a"
    assert payload["review_package"]["product_document"]["artifact_type"] == "product_document"
    assert payload["review_package"]["brief"]["artifact_type"] == "mission_brief"
    assert payload["artifact_refs"]["mission_brief_id"] == "mission_brief:mission-001"
    assert payload["artifact_refs"]["product_document_id"] == "product_document:mission-001"


def test_snapshot_and_timeline_endpoints_return_structured_payloads() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    snapshot_response = client.get("/api/v1/missions/mission-001/snapshot")
    timeline_response = client.get("/api/v1/missions/mission-001/timeline")

    assert snapshot_response.status_code == 200
    snapshot_payload = snapshot_response.json()["payload"]
    assert snapshot_payload["mission_snapshot"]["mission_id"] == "mission-001"
    assert snapshot_payload["governance_summary"]["proposals"][0]["proposal_type"] == "rule"
    assert timeline_response.status_code == 200
    assert timeline_response.json()["events"][0]["event_type"] == "mission:created"


def test_governance_endpoints_return_summary_and_slices() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    governance_response = client.get("/api/v1/missions/mission-001/governance")
    decision_log_response = client.get("/api/v1/missions/mission-001/decision-log")
    failure_registry_response = client.get("/api/v1/missions/mission-001/failure-registry")

    assert governance_response.status_code == 200
    assert governance_response.json()["payload"]["proposals"][0]["proposal_id"] == "proposal-001"
    assert decision_log_response.status_code == 200
    assert decision_log_response.json()["payload"][0]["mission_id"] == "mission-001"
    assert failure_registry_response.status_code == 200
    assert failure_registry_response.json()["payload"][0]["source"] == "execution:T-1"


def test_proposals_endpoint_returns_governance_proposals() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/proposals")

    assert response.status_code == 200
    payload = response.json()
    assert payload["payload"][0]["proposal_type"] == "rule"
    assert payload["payload"][0]["proposal_id"] == "proposal-001"


def test_proposal_decision_endpoint_supports_gate_c_happy_path() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/proposals/proposal-001/decision",
        json={"action": "approve", "comments": "promote this rule"},
    )

    assert response.status_code == 200
    assert response.json()["phase"] == "completed"
    assert response.json()["status"] == "completed"


def test_proposal_decision_endpoint_rejects_revise_action() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/proposals/proposal-001/decision",
        json={"action": "revise", "comments": "not allowed here"},
    )

    assert response.status_code == 422
