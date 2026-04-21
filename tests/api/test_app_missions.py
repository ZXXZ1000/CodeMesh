from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from codemesh.api import create_app
from codemesh.planning import PlanTemplate
from tests.api.test_app import FakeMissionService, FakeRuntime


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_public_api_endpoint_lists_exports() -> None:
    client = TestClient(create_app())
    response = client.get("/meta/public-api")
    assert response.status_code == 200
    payload = response.json()
    assert "public_api" in payload
    assert "build_runtime" in payload["public_api"]
    assert "main" in payload["public_api"]

def test_organization_blueprint_endpoint_returns_runtime_contract() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))
    response = client.get("/meta/organization-blueprint")
    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["artifact_type"] == "organization_blueprint"
    assert payload["identity"] == "CodeMesh Builder"
    assert payload["layers"][0]["layer_id"] == "H0"
    assert "architecture_document" in payload["human_approval_artifacts"]


@pytest.mark.parametrize(
    ("raw_template", "expected_template"),
    (
        ("cli_tool", PlanTemplate.CLI_TOOL),
        ("contract_freeze", PlanTemplate.CONTRACT_FREEZE),
    ),
)
def test_create_mission_endpoint_runs_with_injected_service(
    raw_template: str,
    expected_template: PlanTemplate,
) -> None:
    service = FakeMissionService()
    client = TestClient(create_app(runtime=FakeRuntime(service)))

    response = client.post(
        "/api/v1/missions",
        json={
            "requirement": "Build a user service",
            "module": "api",
            "plan_template": raw_template,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["mission_id"] == "mission-002"
    assert payload["phase"] == "gate_a_pending"
    assert payload["current_gate"] == "gate_a"
    assert service.last_create_request is not None
    assert service.last_create_request["plan_template"] == expected_template


def test_create_mission_endpoint_accepts_modules_list() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions",
        json={"requirement": "Build a user service", "modules": ["app", "api"]},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["mission_id"] == "mission-002"
    assert payload["phase"] == "gate_a_pending"


def test_create_mission_endpoint_rejects_invalid_plan_template() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions",
        json={"requirement": "Build a user service", "plan_template": "desktop_app"},
    )

    assert response.status_code == 422


def test_create_mission_endpoint_rejects_module_and_modules_together() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions",
        json={"requirement": "Build a user service", "module": "app", "modules": ["api"]},
    )

    assert response.status_code == 422


def test_list_and_get_mission_endpoints_return_snapshots() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    list_response = client.get("/api/v1/missions")
    mission_response = client.get("/api/v1/missions/mission-001")

    assert list_response.status_code == 200
    assert list_response.json()["missions"][0]["mission_id"] == "mission-001"
    assert mission_response.status_code == 200
    assert mission_response.json()["status"] == "completed"


def test_delete_mission_endpoint_removes_mission_snapshot() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    delete_response = client.delete("/api/v1/missions/mission-001")
    mission_response = client.get("/api/v1/missions/mission-001")

    assert delete_response.status_code == 200
    assert delete_response.json()["payload"]["deleted"] is True
    assert mission_response.status_code == 404


def test_gate_packet_endpoint_returns_serialized_review_package() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates/gate_a")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["gate"] == "gate_a"
    assert payload["review_package"]["product_document"]["artifact_type"] == "product_document"
    assert payload["review_package"]["brief"]["artifact_type"] == "mission_brief"
    assert payload["review_package"]["cards"][0]["role"] == "jtbd_analyst"


def test_gate_markdown_endpoint_returns_human_view() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates/gate_a/markdown")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["gate"] == "gate_a"
    assert payload["view"] == "human"
    assert "Gate Review" in payload["markdown"]
    assert "Approval focus" in payload["markdown"]


def test_gate_markdown_endpoint_returns_audit_view() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates/gate_a/markdown?view=audit")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["gate"] == "gate_a"
    assert payload["view"] == "audit"
    assert "Gate Review Audit" in payload["markdown"]
    assert "```text" in payload["markdown"]


def test_gate_packets_endpoint_returns_all_gate_packets() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert isinstance(payload, list)
    assert [item["gate"] for item in payload] == ["gate_a", "gate_b", "gate_c"]


def test_gate_decision_endpoint_returns_updated_snapshot() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions/mission-001/gates/gate_a/decision",
        json={"action": "approve", "comments": "looks good"},
    )

    assert response.status_code == 200
    assert response.json()["phase"] == "gate_b_pending"
    assert response.json()["current_gate"] == "gate_b"


def test_artifact_endpoints_return_serialized_payloads() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    brief_response = client.get("/api/v1/missions/mission-001/brief")
    product_document_response = client.get("/api/v1/missions/mission-001/product-document")
    architecture_document_response = client.get(
        "/api/v1/missions/mission-001/architecture-document"
    )
    product_execution_mapping_response = client.get(
        "/api/v1/missions/mission-001/product-execution-mapping"
    )
    cards_response = client.get("/api/v1/missions/mission-001/cards")
    memo_response = client.get("/api/v1/missions/mission-001/option-memo")
    acceptance_response = client.get("/api/v1/missions/mission-001/acceptance")
    artifact_refs_response = client.get("/api/v1/missions/mission-001/artifacts")
    task_tree_response = client.get("/api/v1/missions/mission-001/task-tree")
    task_contracts_response = client.get("/api/v1/missions/mission-001/task-contracts")
    execution_reports_response = client.get("/api/v1/missions/mission-001/execution-reports")
    qa_reports_response = client.get("/api/v1/missions/mission-001/qa-reports")
    branch_acceptance_response = client.get(
        "/api/v1/missions/mission-001/branch-acceptance-reports"
    )
    repository_qa_response = client.get("/api/v1/missions/mission-001/repository-qa-report")
    task_interventions_response = client.get("/api/v1/missions/mission-001/task-interventions")
    runtime_health_response = client.get("/api/v1/missions/mission-001/runtime-health")
    runtime_layout_response = client.get("/api/v1/missions/mission-001/runtime-layout")
    operations_response = client.get("/api/v1/missions/mission-001/operations")
    operations_summary_response = client.get("/api/v1/missions/mission-001/operations/summary")
    operations_diagnosis_response = client.get(
        "/api/v1/missions/mission-001/operations/diagnosis"
    )
    operation_traces_response = client.get("/api/v1/missions/mission-001/operations/traces")
    operation_trace_tree_response = client.get(
        "/api/v1/missions/mission-001/operations/traces/trace-1"
    )
    filtered_operations_response = client.get(
        "/api/v1/missions/mission-001/operations",
        params={"task_id": "T-1", "status_filter": "blocked", "module": "execution"},
    )
    operations_summary_response = client.get(
        "/api/v1/missions/mission-001/operations/summary"
    )
    workspaces_response = client.get("/api/v1/missions/mission-001/workspaces")
    workspace_response = client.get("/api/v1/missions/mission-001/workspaces/T-1")
    operations_response = client.get("/api/v1/missions/mission-001/operations")

    assert brief_response.status_code == 200
    assert brief_response.json()["payload"]["artifact_type"] == "mission_brief"
    assert product_document_response.status_code == 200
    assert product_document_response.json()["payload"]["artifact_type"] == "product_document"
    assert product_document_response.json()["payload"]["recommended_option"] == (
        "service_first_contract_slice"
    )
    assert architecture_document_response.status_code == 200
    assert (
        architecture_document_response.json()["payload"]["artifact_type"]
        == "architecture_document"
    )
    assert (
        architecture_document_response.json()["payload"]["product_document_ref"]
        == "product_document:mission-001"
    )
    assert product_execution_mapping_response.status_code == 200
    assert (
        product_execution_mapping_response.json()["payload"]["artifact_type"]
        == "product_execution_mapping"
    )
    assert (
        product_execution_mapping_response.json()["payload"]["entries"][0]["product_scope_refs"]
        == ["app"]
    )
    assert cards_response.status_code == 200
    assert cards_response.json()["payload"][0]["role"] == "jtbd_analyst"
    assert memo_response.status_code == 200
    assert memo_response.json()["payload"]["artifact_type"] == "option_memo"
    assert acceptance_response.status_code == 200
    assert acceptance_response.json()["payload"]["accepted"] is True
    assert artifact_refs_response.status_code == 200
    assert (
        artifact_refs_response.json()["payload"]["product_execution_mapping_id"]
        == "product_execution_mapping:mission-001"
    )
    assert artifact_refs_response.json()["payload"]["task_tree_id"] == "mission-001:task_tree"
    assert task_tree_response.status_code == 200
    assert any(
        node["task_id"] == "T-1" for node in task_tree_response.json()["payload"]["nodes"]
    )
    assert task_contracts_response.status_code == 200
    assert task_contracts_response.json()["payload"][0]["task_id"] == "T-1"
    assert execution_reports_response.status_code == 200
    assert execution_reports_response.json()["payload"][0]["status"] == "succeeded"
    assert qa_reports_response.status_code == 200
    assert qa_reports_response.json()["payload"][0]["status"] == "pass"
    assert branch_acceptance_response.status_code == 200
    assert branch_acceptance_response.json()["payload"][0]["branch_task_id"] == "B-1"
    assert repository_qa_response.status_code == 200
    assert repository_qa_response.json()["payload"]["status"] == "pass"
    assert task_interventions_response.status_code == 200
    assert task_interventions_response.json()["payload"] == []
    assert runtime_health_response.status_code == 200
    assert runtime_health_response.json()["payload"]["severity"] == "warning"
    assert runtime_health_response.json()["payload"]["primary_inspect_selector"] == (
        "runtime-health"
    )
    assert runtime_layout_response.status_code == 200
    assert runtime_layout_response.json()["payload"]["primary_inspect_selector"] == (
        "runtime-layout"
    )
    assert runtime_layout_response.json()["payload"]["source_of_truth_keys"] == [
        "state_json"
    ]
    assert operations_response.status_code == 200
    assert operations_response.json()["payload"][0]["event"] == "missions.mission.create"
    assert operations_summary_response.status_code == 200
    assert operations_summary_response.json()["payload"]["total_count"] == 3
    assert operations_summary_response.json()["payload"]["trace_count"] == 1
    assert operation_traces_response.status_code == 200
    assert operation_traces_response.json()["payload"][0]["trace_id"] == "trace-1"
    assert operation_trace_tree_response.status_code == 200
    assert operation_trace_tree_response.json()["payload"]["root_span_id"] == "span-1"
    assert operations_diagnosis_response.status_code == 200
    assert operations_diagnosis_response.json()["payload"]["recommended_surface"] == (
        "operation_trace_tree"
    )
    assert operations_diagnosis_response.json()["payload"]["latest_failure_event"] == (
        "execution.task.run"
    )
    assert operations_diagnosis_response.json()["payload"]["primary_inspect_selector"] == (
        "operations-traces"
    )
    assert filtered_operations_response.status_code == 200
    assert filtered_operations_response.json()["payload"][0]["status"] == "blocked"
    assert operations_summary_response.status_code == 200
    assert operations_summary_response.json()["payload"]["total_count"] == 3
    assert workspaces_response.status_code == 200
    assert workspaces_response.json()["payload"][1]["metadata"]["workspace_exists"] is False
    assert workspace_response.status_code == 200
    assert workspace_response.json()["payload"]["task_id"] == "T-1"


def test_task_details_endpoint_returns_aggregated_task_payload() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/tasks/T-1")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-1"
    assert payload["node"]["task_id"] == "T-1"
    assert payload["task_contract"]["title"] == "bootstrap slice"
    assert payload["execution_report"]["status"] == "succeeded"
    assert payload["qa_report"]["status"] == "pass"
    assert payload["module_delivery_bundle"] is None
    assert payload["task_interventions"] == []
    assert payload["workspace"]["task_id"] == "T-1"
    assert payload["patch"]["task_id"] == "T-1"


def test_task_details_endpoint_returns_branch_bundle_for_branch_node() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/tasks/B-1")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "B-1"
    assert payload["node"]["node_type"] == "branch"
    assert payload["branch_acceptance_report"]["status"] == "pass"
    assert payload["module_delivery_bundle"]["artifact_type"] == "module_delivery_bundle"
    assert payload["module_delivery_bundle"]["branch_task_id"] == "B-1"
    assert payload["module_delivery_bundle"]["summary"] == "module app integrated cleanly"


def test_task_details_endpoint_returns_404_for_unknown_task() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/tasks/T-99")

    assert response.status_code == 404


def test_patch_endpoint_returns_serialized_patch_payload() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/patches/T-1")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["task_id"] == "T-1"
    assert payload["patch_empty"] is False
    assert payload["patch_changed_files"] == ["src/app.py"]
    assert "-print('before')" in payload["content"]
    assert "+print('after')" in payload["content"]


def test_module_delivery_bundles_endpoint_returns_serialized_payloads() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/module-delivery-bundles")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload[0]["artifact_type"] == "module_delivery_bundle"
    assert payload[0]["branch_task_id"] == "B-1"
    assert payload[0]["child_deliveries"][0]["task_id"] == "T-1"


def test_upward_review_chain_endpoint_returns_serialized_payload() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/upward-review-chain")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["artifact_type"] == "upward_review_chain"
    assert payload["overall_status"] == "blocked"
    assert payload["layers"][0]["layer_id"] == "L4"
