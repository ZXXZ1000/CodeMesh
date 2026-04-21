from __future__ import annotations

from codemesh.gates import GateAction, GateDecision, GateName
from tests.missions.test_mission_control import build_control_service


def test_stage_statuses_and_pending_approval_use_real_mission_control() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id

    stages = service.get_stage_statuses(mission_id)
    approvals = service.list_approvals(status="pending", mission_id=mission_id)
    approval_detail = service.get_approval(f"{mission_id}:gate_a")

    assert stages["mission_id"] == mission_id
    assert stages["stages"][1]["stage"] == "S1"
    assert stages["stages"][1]["status"] == "waiting_human_approval"
    assert approvals["items"][0]["approval_id"] == f"{mission_id}:gate_a"
    assert approval_detail["type"] == "product_document_approval"
    assert approval_detail["allowed_decisions"] == ("approve", "revise", "reject")
    assert approval_detail["checklist"][0]["key"] == "product_narrative"


def test_execution_and_integrity_summaries_use_real_mission_control() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")
    mission_id = record.mission_snapshot.mission_id

    execution_summary = service.get_execution_summary(mission_id)
    integrity_summary = service.get_integrity_summary(mission_id)

    assert execution_summary["mission_id"] == mission_id
    assert execution_summary["total_tasks"] > 0
    assert execution_summary["completed"] == execution_summary["total_tasks"]
    assert execution_summary["status"] == "completed"
    assert integrity_summary["mission_id"] == mission_id
    assert integrity_summary["mock_or_stub_detected"] is True
    assert integrity_summary["configured_executor_kind"] == "stub"
    assert integrity_summary["status"] == "failed"


def test_artifact_library_versions_and_diff_follow_revision_lineage() -> None:
    service = build_control_service()
    created = service.create_mission("Build a user service")
    mission_id = created.mission_snapshot.mission_id
    base_product_document_id = created.artifact_refs.product_document_id

    revised = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName.GATE_A,
            action=GateAction.REVISE,
            comments="Tighten the approved module set.",
        ),
    )
    revised_product_document_id = revised.artifact_refs.product_document_id

    library = service.list_artifact_library(mission_id, artifact_type="product_document")
    versions = service.get_artifact_versions(revised_product_document_id)
    diff_payload = service.get_artifact_diff(revised_product_document_id)
    detail = service.get_artifact_detail(revised_product_document_id)

    assert base_product_document_id != revised_product_document_id
    assert revised_product_document_id.endswith(":rev:1")
    assert library["mission_id"] == mission_id
    assert [item["lineage_version"] for item in library["items"]] == [2, 1]
    assert library["items"][0]["status"] == "current"
    assert library["items"][1]["status"] == "superseded"
    assert versions["lineage_id"] == base_product_document_id
    assert [item["lineage_version"] for item in versions["versions"]] == [1, 2]
    assert diff_payload["from_version"] == 1
    assert diff_payload["to_version"] == 2
    assert diff_payload["summary"] == "diff between lineage version 1 and 2"
    assert detail["current"] is True
    assert detail["lineage_version"] == 2


def test_reviews_and_strategic_validation_reflect_real_chain_state() -> None:
    service = build_control_service()
    record = service.create_and_run("Build a user service")
    mission_id = record.mission_snapshot.mission_id

    reviews = service.get_reviews_summary(mission_id)
    strategic = service.get_strategic_validation(mission_id)

    assert reviews["mission_id"] == mission_id
    assert reviews["status"] == "failed"
    assert reviews["final_decision"] == "rework_required"
    assert [item["review_id"] for item in reviews["items"]] == [
        f"{mission_id}:L4",
        f"{mission_id}:L3",
        f"{mission_id}:L2",
    ]

    assert strategic["mission_id"] == mission_id
    assert strategic["status"] == "failed"
    assert strategic["final_decision"] == "rework_required"
    assert strategic["verification_summary"]["all_task_contracts_satisfied"] is True
    assert strategic["validation_summary"]["mock_or_stub_detected"] is True
