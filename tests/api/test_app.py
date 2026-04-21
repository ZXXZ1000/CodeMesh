from __future__ import annotations

import difflib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from codemesh.api import MissionNotFoundError
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionControlError, MissionEvent, MissionEventStore
from codemesh.planning import PlanTemplate


class FakeMissionService:
    def __init__(self) -> None:
        self.last_create_request: dict[str, Any] | None = None
        self._missions = {
            "mission-001": {
                "mission_id": "mission-001",
                "status": "completed",
                "phase": "completed",
                "current_gate": None,
                "artifact_ids": ("mission_brief:mission-001", "option_memo:mission-001"),
            }
        }
        self._events: dict[str, list[MissionEvent]] = {
            "mission-001": [
                MissionEvent(
                    mission_id="mission-001",
                    event_id=1,
                    event_type="mission:created",
                    payload={"requirement": "Build a user service"},
                ),
                MissionEvent(
                    mission_id="mission-001",
                    event_id=2,
                    event_type="gate:pending",
                    payload={"gate_id": "gate_a"},
                ),
            ]
        }
        self._governance_summaries: dict[str, dict[str, Any]] = {
            "mission-001": {
                "decisions": [
                    {
                        "mission_id": "mission-001",
                        "summary": "existing governance review completed",
                        "artifact_refs": ["option_memo:mission-001"],
                    }
                ],
                "failures": [
                    {
                        "source": "execution:T-1",
                        "summary": "duplicate test basenames",
                        "retry_directive": "retry",
                        "unresolved_risks": ["duplicate test basenames"],
                    }
                ],
                "proposals": [
                    {
                        "proposal_id": "proposal-001",
                        "artifact_type": "skill_proposal",
                        "version": 1,
                        "proposal_type": "rule",
                        "title": "Stabilize recurring execution failures",
                        "rationale": (
                            "Repeated unresolved risks indicate the contract is too loose."
                        ),
                        "recommendation": (
                            "Promote these recurring risks into rules: "
                            "duplicate test basenames"
                        ),
                        "source_failure_refs": ["execution:T-1"],
                        "status": "pending",
                    }
                ],
            }
        }
        self._workspace_entries: dict[str, list[dict[str, Any]]] = {
            "mission-001": [
                self._build_workspace_entry(
                    mission_id="mission-001",
                    task_id="T-1",
                    lifecycle_status="active",
                    workspace_exists=True,
                    recovery_action="open",
                    recommended_action="open_workspace",
                    recovery_hint="workspace is active and can be opened directly",
                ),
                self._build_workspace_entry(
                    mission_id="mission-001",
                    task_id="T-2",
                    lifecycle_status="cleaned",
                    workspace_exists=False,
                    recovery_action="none",
                    recommended_action="retry_to_recreate",
                    recovery_hint="workspace has already been cleaned",
                    finalized_reason="cleanup_completed",
                    terminal=True,
                ),
                self._build_workspace_entry(
                    mission_id="mission-001",
                    task_id="T-3",
                    lifecycle_status="retained",
                    workspace_exists=True,
                    recovery_action="retry",
                    recommended_action="retry",
                    recovery_hint="workspace was retained after a blocked execution",
                    retry_safe=True,
                    recovery_state="retryable",
                ),
                self._build_workspace_entry(
                    mission_id="mission-001",
                    task_id="T-4",
                    lifecycle_status="merged",
                    workspace_exists=True,
                    recovery_action="cleanup",
                    recommended_action="cleanup",
                    recovery_hint="workspace changes were merged back and can be cleaned",
                    cleanup_safe=True,
                    recovery_state="cleanup_ready",
                ),
            ]
        }
        self._event_store = MissionEventStore()
        for mission_id, events in self._events.items():
            self._event_store.restore(mission_id, tuple(events))

    def create_mission(
        self,
        requirement: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
        plan_template: PlanTemplate | None = None,
    ) -> dict[str, Any]:
        planning_modules = modules or ((module,) if module is not None else ())
        self.last_create_request = {
            "requirement": requirement,
            "module": module,
            "modules": planning_modules,
            "plan_template": plan_template,
        }
        mission = {
            "mission_id": "mission-002",
            "status": "active",
            "phase": "gate_a_pending",
            "current_gate": "gate_a",
            "artifact_ids": (
                "mission_brief:mission-002",
                "viewpoint_cards:mission-002",
                "option_memo:mission-002",
            ),
            "requirement": requirement,
            "module": module,
            "planning_modules": planning_modules,
            "planning_template": plan_template.value if plan_template is not None else None,
        }
        self._missions["mission-002"] = mission
        self._events["mission-002"] = [
            MissionEvent(
                mission_id="mission-002",
                event_id=1,
                event_type="mission:created",
                payload={
                    "requirement": requirement,
                    "module": module,
                    "modules": list(planning_modules),
                    "plan_template": (
                        plan_template.value if plan_template is not None else None
                    ),
                },
            ),
            MissionEvent(
                mission_id="mission-002",
                event_id=2,
                event_type="gate:pending",
                payload={"gate_id": "gate_a"},
            ),
        ]
        self._event_store.restore("mission-002", tuple(self._events["mission-002"]))
        self._governance_summaries["mission-002"] = {
            "decisions": [],
            "failures": [],
            "proposals": [],
        }
        return self._record_payload(
            "mission-002",
            requirement=requirement,
            module=module,
            planning_modules=planning_modules,
            planning_template=plan_template.value if plan_template is not None else None,
        )

    def decide_gate(
        self,
        mission_id: str,
        decision: GateDecision,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        mission = dict(self.get_mission(mission_id))
        if "mission_snapshot" in mission:
            mission = dict(mission["mission_snapshot"])
        if decision.gate == GateName.GATE_A and decision.action == GateAction.APPROVE:
            mission.update(
                {
                    "phase": "gate_b_pending",
                    "current_gate": "gate_b",
                    "artifact_ids": (
                        "mission_brief:mission-002",
                        "viewpoint_cards:mission-002",
                        "option_memo:mission-002",
                        "mission-002:task_tree",
                    ),
                }
            )
        elif decision.gate == GateName.GATE_B and decision.action == GateAction.APPROVE:
            mission.update(
                {
                    "status": "completed",
                    "phase": "completed",
                    "current_gate": None,
                }
            )
            self._governance_summaries[mission_id] = {
                "decisions": [
                    {
                        "mission_id": mission_id,
                        "summary": "mission completed through gate approval flow",
                        "artifact_refs": list(mission["artifact_ids"]),
                    }
                ],
                "failures": [],
                "proposals": [],
            }
        self._missions[mission_id] = mission
        self._append_event(
            mission_id,
            "gate:decided",
            {"gate_id": decision.gate.value, "action": decision.action.value},
        )
        return self._record_payload(mission_id)

    def get_proposals(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return list(self._governance_summaries[mission_id]["proposals"])

    def decide_proposal(
        self,
        mission_id: str,
        proposal_id: str,
        *,
        action: str,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        proposals = list(self._governance_summaries[mission_id]["proposals"])
        for index, proposal in enumerate(proposals):
            if proposal.get("proposal_id") != proposal_id:
                continue
            updated = dict(proposal)
            updated["status"] = "approved" if action == "approve" else "rejected"
            updated["decision_comments"] = comments
            updated["decided_by"] = decided_by
            proposals[index] = updated
            self._governance_summaries[mission_id]["proposals"] = proposals
            self._missions[mission_id] = {
                **self._missions[mission_id],
                "status": "completed",
                "phase": "completed",
                "current_gate": None,
            }
            return self._record_payload(mission_id)
        raise MissionNotFoundError(f"proposal {proposal_id!r} not found")

    def list_missions(self) -> list[dict[str, Any]]:
        return list(self._missions.values())

    def get_mission(self, mission_id: str) -> dict[str, Any]:
        mission = self._missions.get(mission_id)
        if mission is None:
            raise MissionNotFoundError(f"mission {mission_id!r} not found")
        return self._record_payload(mission_id)

    def get_stage_statuses(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        mission = self._missions[mission_id]
        phase = mission["phase"]
        current_gate = mission.get("current_gate")
        stage_rows = [
            {
                "stage": "S0",
                "name": "Strategic Input",
                "status": "completed",
                "main_artifact_id": f"mission_brief:{mission_id}",
                "approval_id": None,
                "blocked_by": None,
            },
            {
                "stage": "S1",
                "name": "Product Convergence",
                "status": (
                    "waiting_human_approval"
                    if current_gate == "gate_a"
                    else "completed"
                ),
                "main_artifact_id": f"product_document:{mission_id}",
                "approval_id": (
                    f"{mission_id}:gate_a" if current_gate == "gate_a" else None
                ),
                "blocked_by": None,
            },
            {
                "stage": "S2",
                "name": "Architecture Convergence",
                "status": (
                    "waiting_human_approval"
                    if current_gate == "gate_b"
                    else "completed"
                    if phase == "completed"
                    else "not_started"
                ),
                "main_artifact_id": f"architecture_document:{mission_id}",
                "approval_id": (
                    f"{mission_id}:gate_b" if current_gate == "gate_b" else None
                ),
                "blocked_by": (
                    "product_document_approval_required"
                    if current_gate == "gate_a"
                    else None
                ),
            },
            {
                "stage": "S3",
                "name": "Planning & Contracts",
                "status": "completed" if phase == "completed" else "not_started",
                "main_artifact_id": f"{mission_id}:task_tree",
                "approval_id": None,
                "blocked_by": (
                    "product_document_approval_required"
                    if current_gate == "gate_a"
                    else "architecture_document_approval_required"
                    if current_gate == "gate_b"
                    else None
                ),
            },
            {
                "stage": "S4",
                "name": "Atomic Execution",
                "status": "completed" if phase == "completed" else "not_started",
                "main_artifact_id": f"{mission_id}:execution_report:T-1",
                "approval_id": None,
                "blocked_by": (
                    "product_document_approval_required"
                    if current_gate == "gate_a"
                    else "architecture_document_approval_required"
                    if current_gate == "gate_b"
                    else None
                ),
            },
            {
                "stage": "S5",
                "name": "Review & Strategic Acceptance",
                "status": "completed" if phase == "completed" else "not_started",
                "main_artifact_id": f"{mission_id}:repository_qa_report",
                "approval_id": None,
                "blocked_by": (
                    "product_document_approval_required"
                    if current_gate == "gate_a"
                    else "architecture_document_approval_required"
                    if current_gate == "gate_b"
                    else None
                ),
            },
        ]
        return {"mission_id": mission_id, "stages": stage_rows}

    def list_approvals(
        self,
        *,
        status: str | None = None,
        mission_id: str | None = None,
    ) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        mission_ids = [mission_id] if mission_id is not None else list(self._missions)
        for current_mission_id in mission_ids:
            self._ensure_exists(current_mission_id)
            mission = self._missions[current_mission_id]
            current_gate = mission.get("current_gate")
            if current_gate == "gate_a":
                items.append(
                    {
                        "approval_id": f"{current_mission_id}:gate_a",
                        "mission_id": current_mission_id,
                        "type": "product_document_approval",
                        "status": "pending",
                        "gate": "gate_a",
                        "stage": "S1",
                        "title": "Approve Product Document",
                        "artifact_id": f"product_document:{current_mission_id}",
                    }
                )
            if current_gate == "gate_b":
                items.append(
                    {
                        "approval_id": f"{current_mission_id}:gate_b",
                        "mission_id": current_mission_id,
                        "type": "architecture_document_approval",
                        "status": "pending",
                        "gate": "gate_b",
                        "stage": "S2",
                        "title": "Approve Architecture Document",
                        "artifact_id": f"architecture_document:{current_mission_id}",
                    }
                )
        if status is not None:
            items = [item for item in items if item["status"] == status]
        return {"items": items}

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        mission_id, gate = approval_id.rsplit(":", maxsplit=1)
        self._ensure_exists(mission_id)
        if gate == "gate_a":
            return {
                "approval_id": approval_id,
                "mission_id": mission_id,
                "type": "product_document_approval",
                "status": "pending",
                "gate": "gate_a",
                "stage": "S1",
                "title": "Approve Product Document",
                "artifact_id": f"product_document:{mission_id}",
                "artifact_type": "product_document",
                "summary": "Gate A is waiting for human approval.",
                "artifact_refs": [
                    f"product_document:{mission_id}",
                    f"gate_a_markdown:{mission_id}",
                ],
                "allowed_decisions": ["approve", "revise", "reject"],
                "checklist": [
                    {
                        "key": "product_narrative",
                        "label": "产品叙事清楚",
                        "status": "passed",
                        "detail": "Keep the first delivery auditable and small.",
                    },
                    {
                        "key": "acceptance_criteria",
                        "label": "成功标准明确",
                        "status": "passed",
                        "detail": "service boundary is approved",
                    },
                ],
            }
        if gate == "gate_b":
            return {
                "approval_id": approval_id,
                "mission_id": mission_id,
                "type": "architecture_document_approval",
                "status": "pending",
                "gate": "gate_b",
                "stage": "S2",
                "title": "Approve Architecture Document",
                "artifact_id": f"architecture_document:{mission_id}",
                "artifact_type": "architecture_document",
                "summary": "Gate B is waiting for human approval.",
                "artifact_refs": [
                    f"architecture_document:{mission_id}",
                    f"product_execution_mapping:{mission_id}",
                ],
                "allowed_decisions": ["approve", "revise", "reject"],
                "checklist": [
                    {
                        "key": "goal_alignment",
                        "label": "目标对齐完成",
                        "status": "passed",
                        "detail": "items=1",
                    },
                    {
                        "key": "documentation_check",
                        "label": "文档约束通过",
                        "status": "passed",
                        "detail": "items=1",
                    },
                ],
            }
        raise MissionNotFoundError(f"approval {approval_id!r} not found")

    def get_execution_summary(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "status": "completed",
            "summary": "1/1 tasks completed; 0 running, 0 blocked, 0 failed, 0 not started",
            "total_tasks": 1,
            "completed": 1,
            "running": 0,
            "blocked": 0,
            "failed": 0,
            "not_started": 0,
            "current_tasks": [],
        }

    def get_integrity_summary(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "real_ai_required": True,
            "mock_or_stub_detected": False,
            "silent_fallback_detected": False,
            "status": "warning",
            "runtime_health_severity": "warning",
            "configured_executor_kind": "external_command",
            "summary": "runtime health=warning; pass=4, warn=1, fail=0",
            "issues": ["runtime health=warning; pass=4, warn=1, fail=0"],
        }

    def list_artifact_library(
        self,
        mission_id: str,
        *,
        artifact_type: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        items = self._artifact_library_items(mission_id)
        if artifact_type is not None:
            items = [item for item in items if item["artifact_type"] == artifact_type]
        return {"mission_id": mission_id, "items": items}

    def get_artifact_detail(self, artifact_id: str) -> dict[str, Any]:
        for mission_id in self._missions:
            for detail in self._artifact_detail_items(mission_id):
                if detail["artifact_id"] == artifact_id:
                    return deepcopy(detail)
        raise MissionNotFoundError(f"artifact {artifact_id!r} not found")

    def get_artifact_versions(self, artifact_id: str) -> dict[str, Any]:
        detail = self.get_artifact_detail(artifact_id)
        lineage_id = detail["lineage_id"]
        mission_id = detail["mission_id"]
        versions = [
            {
                "artifact_id": item["artifact_id"],
                "lineage_version": item["lineage_version"],
                "status": item["status"],
                "created_at": item["created_at"],
            }
            for item in self._artifact_library_items(mission_id)
            if item["lineage_id"] == lineage_id
        ]
        versions.sort(key=lambda item: item["lineage_version"])
        return {
            "artifact_id": artifact_id,
            "mission_id": mission_id,
            "lineage_id": lineage_id,
            "versions": versions,
        }

    def export_artifact(self, artifact_id: str, *, format: str = "json") -> dict[str, Any]:
        detail = self.get_artifact_detail(artifact_id)
        if format == "json":
            content = json.dumps(
                detail["content"],
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            media_type = "application/json"
        elif (
            detail["content_format"] == "markdown"
            and isinstance(detail["content"].get("markdown"), str)
        ):
            content = detail["content"]["markdown"]
            media_type = "text/markdown"
        else:
            content = "\n".join(
                [
                    f"# {detail['title']}",
                    "",
                    "```json",
                    json.dumps(
                        detail["content"],
                        ensure_ascii=False,
                        indent=2,
                        sort_keys=True,
                    ),
                    "```",
                ]
            )
            media_type = "text/markdown"
        return {
            "artifact_id": artifact_id,
            "mission_id": detail["mission_id"],
            "format": format,
            "media_type": media_type,
            "content": content,
        }

    def get_artifact_diff(
        self,
        artifact_id: str,
        *,
        from_version: int | None = None,
        to_version: int | None = None,
    ) -> dict[str, Any]:
        versions_payload = self.get_artifact_versions(artifact_id)
        versions = versions_payload["versions"]
        if from_version is None or to_version is None:
            if len(versions) < 2:
                only = versions[0]
                return {
                    "artifact_id": artifact_id,
                    "mission_id": versions_payload["mission_id"],
                    "lineage_id": versions_payload["lineage_id"],
                    "from_version": only["lineage_version"],
                    "to_version": only["lineage_version"],
                    "diff_format": "unified",
                    "diff": "",
                    "summary": "artifact lineage has only one version",
                }
            from_version = versions[-2]["lineage_version"]
            to_version = versions[-1]["lineage_version"]

        details_by_artifact_id = {
            version["artifact_id"]: self.get_artifact_detail(version["artifact_id"])
            for version in versions
        }
        details_by_version = {
            detail["lineage_version"]: detail
            for detail in details_by_artifact_id.values()
        }
        if from_version not in details_by_version or to_version not in details_by_version:
            raise MissionNotFoundError(
                f"artifact lineage version not found for {artifact_id!r}"
            )
        from_detail = details_by_version[from_version]
        to_detail = details_by_version[to_version]
        diff = "\n".join(
            difflib.unified_diff(
                json.dumps(
                    from_detail["content"],
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ).splitlines(),
                json.dumps(
                    to_detail["content"],
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ).splitlines(),
                fromfile=from_detail["artifact_id"],
                tofile=to_detail["artifact_id"],
                lineterm="",
            )
        )
        return {
            "artifact_id": artifact_id,
            "mission_id": versions_payload["mission_id"],
            "lineage_id": versions_payload["lineage_id"],
            "from_version": from_version,
            "to_version": to_version,
            "diff_format": "unified",
            "diff": diff,
            "summary": f"diff between lineage version {from_version} and {to_version}",
        }

    def get_reviews_summary(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        proposals = self._governance_summaries[mission_id]["proposals"]
        pending_count = sum(1 for proposal in proposals if proposal["status"] == "pending")
        return {
            "mission_id": mission_id,
            "status": "blocked" if pending_count else "passed",
            "final_decision": "blocked" if pending_count else "strategically_accepted",
            "items": [
                {
                    "review_id": f"{mission_id}:L4",
                    "type": "verification",
                    "status": "passed",
                    "title": "Planning/Contract Layer",
                    "summary": "task contracts and module delivery evidence are aligned",
                    "artifact_refs": [f"{mission_id}:task_tree"],
                },
                {
                    "review_id": f"{mission_id}:L3",
                    "type": "validation",
                    "status": "passed",
                    "title": "Architecture Layer",
                    "summary": "delivery remains inside the approved architecture boundary",
                    "artifact_refs": [f"architecture_document:{mission_id}"],
                },
                {
                    "review_id": f"{mission_id}:governance",
                    "type": "governance",
                    "status": "blocked" if pending_count else "passed",
                    "title": "Governance Review",
                    "summary": (
                        f"{pending_count} pending governance proposals"
                        if pending_count
                        else "governance proposals have been resolved"
                    ),
                    "artifact_refs": [proposal["proposal_id"] for proposal in proposals],
                },
            ],
        }

    def get_strategic_validation(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        proposals = self._governance_summaries[mission_id]["proposals"]
        pending = any(proposal["status"] == "pending" for proposal in proposals)
        return {
            "mission_id": mission_id,
            "status": "blocked" if pending else "warning",
            "final_decision": "blocked" if pending else "review_required",
            "verification_summary": {
                "all_task_contracts_satisfied": True,
                "all_required_tests_present": True,
                "all_required_docs_present": True,
            },
            "validation_summary": {
                "matches_strategic_intent": True,
                "matches_product_document": True,
                "matches_architecture_document": True,
                "mock_or_stub_detected": False,
            },
        }

    def delete_mission(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        self._missions.pop(mission_id, None)
        self._events.pop(mission_id, None)
        self._governance_summaries.pop(mission_id, None)
        self._workspace_entries.pop(mission_id, None)
        self._event_store.clear_mission(mission_id)
        return {"mission_id": mission_id, "deleted": True}

    def get_gate_packet(self, mission_id: str, gate_name: GateName) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        mission = self._missions[mission_id]
        payload: dict[str, Any] = {
            "mission_id": mission_id,
            "gate": gate_name.value,
            "status": "waiting" if mission.get("current_gate") == gate_name.value else "idle",
            "current_phase": mission["phase"],
            "current_gate": mission.get("current_gate"),
            "artifact_refs": self.get_artifact_refs(mission_id),
            "decision_history": [],
            "allowed_actions": ["approve", "revise", "reject"],
            "summary": f"{gate_name.value} review package",
        }
        if gate_name == GateName.GATE_A:
            payload["review_package"] = {
                "product_document": self.get_product_document(mission_id),
                "goal_brief": self.get_goal_brief(mission_id),
                "brief": self.get_brief(mission_id),
                "option_memo": self.get_option_memo(mission_id),
                "cards": self.get_cards(mission_id),
            }
            return payload
        if gate_name == GateName.GATE_B:
            payload["review_package"] = {
                "product_document": self.get_product_document(mission_id),
                "oss_leverage_memo": self.get_oss_leverage_memo(mission_id),
                "architecture_document": self.get_architecture_document(mission_id),
                "product_execution_mapping": self.get_product_execution_mapping(mission_id),
                "brief": self.get_brief(mission_id),
                "option_memo": self.get_option_memo(mission_id),
                "goal_brief_preview": self.get_goal_brief(mission_id),
                "cards": self.get_cards(mission_id),
                "gate_b_checklist": {
                    "goal_alignment": [
                        {
                            "claim": "architecture preserves the approved product module set",
                            "status": "covered",
                            "evidence": ["product modules: app, api"],
                        }
                    ],
                    "requirement_coverage": [
                        {
                            "criterion": (
                                "execution module responsibilities are explicitly "
                                "traceable"
                            ),
                            "status": "covered",
                            "evidence": ["app -> app [direct]", "api -> api [direct]"],
                        }
                    ],
                    "risk_assessment": [],
                    "documentation_check": [
                        {
                            "item": "architecture document declares module responsibilities",
                            "status": "pass",
                        }
                    ],
                },
            }
            return payload
        payload["allowed_actions"] = ["approve", "reject"]
        payload["review_package"] = {
            "governance": self.get_governance(mission_id),
            "decision_log": self.get_decision_log(mission_id),
            "failure_registry": self.get_failure_registry(mission_id),
            "proposals": self.get_proposals(mission_id),
        }
        return payload

    def get_brief(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {"artifact_type": "mission_brief", "goal": "Build a user service"}

    def get_goal_brief(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {"artifact_type": "goal_brief", "goal": "Build a user service"}
    def get_organization_blueprint(self) -> dict[str, Any]:
        return {
            "artifact_type": "organization_blueprint",
            "identity": "CodeMesh Builder",
            "layers": [
                {"layer_id": "H0", "name": "Human Sponsor"},
                {"layer_id": "L3", "name": "Architecture Convergence Layer"},
            ],
            "human_approval_artifacts": ["product_document", "architecture_document"],
            "review_chain": ["L6.atomic_codex_executor -> L5.domain_delivery_lead"],
        }

    def get_product_document(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "product_document",
            "title": "Build a user service",
            "goal": "Build a user service",
            "problem_statement": "Converge the first approved slice.",
            "target_outcome": "Approve one bounded service slice before execution.",
            "user_value": "Keep the first delivery auditable and small.",
            "recommended_option": "service_first_contract_slice",
            "recommended_modules": ["app", "api"],
            "decision_rationale": "Prefer explicit service boundaries first.",
            "acceptance_criteria": ["service boundary is approved"],
            "viewpoints": [{"role": "product_strategist", "stance": "Keep the slice small."}],
        }

    def get_architecture_document(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "architecture_document",
            "title": "Build a user service Architecture",
            "goal": "Build a user service",
            "product_document_ref": f"product_document:{mission_id}",
            "approved_product_modules": ["app", "api"],
            "recommended_modules": ["app", "api"],
            "module_responsibilities": [
                {
                    "module": "app",
                    "responsibility": "Own the approved app slice.",
                    "product_scope_refs": ["app"],
                },
                {
                    "module": "api",
                    "responsibility": "Own the approved api slice.",
                    "product_scope_refs": ["api"],
                },
            ],
            "data_flow": [{"step": 1, "source": "approved product document"}],
            "interface_contracts": [{"name": "product_to_architecture"}],
            "boundary_rules": [{"rule": "Modules consume approved artifacts only."}],
            "task_decomposition_rules": ["Create one branch node per module before leaf tasks."],
            "implementation_constraints": ["no mock runtime mainline"],
            "acceptance_alignment": ["service boundary is approved"],
            "decision_rationale": "Prefer explicit service boundaries first.",
        }

    def get_product_execution_mapping(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "product_execution_mapping",
            "product_document_ref": f"product_document:{mission_id}",
            "architecture_document_ref": f"architecture_document:{mission_id}",
            "approved_product_modules": ["app", "api"],
            "execution_modules": ["app", "api"],
            "entries": [
                {
                    "execution_module": "app",
                    "product_scope_refs": ["app"],
                    "status": "direct",
                    "rationale": "execution module app matches the approved product module name",
                },
                {
                    "execution_module": "api",
                    "product_scope_refs": ["api"],
                    "status": "direct",
                    "rationale": "execution module api matches the approved product module name",
                },
            ],
            "uncovered_product_modules": [],
            "summary": "all execution modules are explicitly traceable to approved product modules",
        }

    def get_oss_leverage_memo(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "oss_leverage_memo",
            "decision": "reuse_or_vendor_if_real_candidate_passes_review_else_rebuild",
            "rationale": "Architecture freeze requires an explicit reuse or rebuild judgment.",
            "candidate_components": ["module:app", "module:api"],
            "license_risks": ["license review required before adopting external code"],
            "maturity_risks": [
                "candidate maturity must be inspected before architecture freeze"
            ],
            "extensibility_notes": [
                "preserve module boundaries so vendor or rebuild stays reversible"
            ],
        }

    def get_cards(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"role": "jtbd_analyst", "summary": "prefer typed boundaries"}]

    def get_option_memo(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "option_memo",
            "recommended_option": "service_first_contract_slice",
            "modules": ["app", "api"],
        }

    def get_gate_markdown(self, mission_id: str, gate_name: GateName) -> str:
        self._ensure_exists(mission_id)
        return (
            "# Gate Review\n\n"
            f"Current gate: {gate_name.value}\n\n"
            "## Approval focus\n"
            "- Check whether the human-readable evidence is sufficient."
        )

    def get_gate_markdown_audit(self, mission_id: str, gate_name: GateName) -> str:
        self._ensure_exists(mission_id)
        return (
            "# Gate Review Audit\n\n"
            f"Current gate: {gate_name.value}\n\n"
            "## Role Prompt\n"
            "```text\n"
            "Strategic Owner: keep the goal boundary explicit.\n"
            "```\n"
        )

    def get_acceptance(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {"accepted": True, "criteria": ["qa pass"]}

    def get_governance(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return dict(self._governance_summaries[mission_id])

    def get_decision_log(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return list(self._governance_summaries[mission_id]["decisions"])

    def get_failure_registry(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return list(self._governance_summaries[mission_id]["failures"])

    def get_artifact_refs(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_brief_id": f"mission_brief:{mission_id}",
            "product_document_id": f"product_document:{mission_id}",
            "architecture_document_id": f"architecture_document:{mission_id}",
            "product_execution_mapping_id": f"product_execution_mapping:{mission_id}",
            "viewpoint_cards_id": f"viewpoint_cards:{mission_id}",
            "option_memo_id": f"option_memo:{mission_id}",
            "gate_a_markdown_id": f"gate_a_markdown:{mission_id}",
            "gate_a_markdown_audit_id": f"gate_a_markdown_audit:{mission_id}",
            "gate_b_markdown_id": f"gate_b_markdown:{mission_id}",
            "gate_b_markdown_audit_id": f"gate_b_markdown_audit:{mission_id}",
            "task_tree_id": f"{mission_id}:task_tree",
            "task_contract_ids": (f"{mission_id}:task_contract:T-1",),
            "execution_report_ids": (f"{mission_id}:execution_report:T-1",),
            "qa_report_ids": (f"{mission_id}:qa_report:T-1",),
            "branch_acceptance_report_ids": (f"{mission_id}:branch_acceptance_report:B-1",),
            "module_delivery_bundle_ids": (f"{mission_id}:module_delivery_bundle:B-1",),
            "repository_qa_report_id": f"{mission_id}:repository_qa_report",
        }

    def get_task_tree(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "nodes": [
                {
                    "task_id": "B-1",
                    "name": "app module branch",
                    "node_type": "branch",
                    "children": ["T-1"],
                },
                {"task_id": "T-1", "name": "bootstrap slice", "node_type": "leaf"},
            ],
        }

    def get_task_contracts(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "title": "bootstrap slice", "module": "app"}]

    def get_execution_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "status": "succeeded"}]

    def get_qa_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "status": "pass"}]

    def get_branch_acceptance_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"branch_task_id": "B-1", "status": "pass"}]

    def get_module_delivery_bundles(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [
            {
                "artifact_type": "module_delivery_bundle",
                "version": 1,
                "module": "app",
                "branch_task_id": "B-1",
                "status": "pass",
                "summary": "module app integrated cleanly",
                "child_deliveries": [
                    {
                        "task_id": "T-1",
                        "contract_id": f"{mission_id}:task_contract:T-1",
                        "execution_report_id": f"{mission_id}:execution_report:T-1",
                        "qa_report_id": f"{mission_id}:qa_report:T-1",
                        "execution_status": "succeeded",
                        "qa_status": "pass",
                        "execution_summary": "bootstrap slice applied",
                        "qa_summary": "qa passed",
                    }
                ],
                "branch_acceptance_report_id": f"{mission_id}:branch_acceptance_report:B-1",
                "branch_acceptance_status": "pass",
                "branch_acceptance_summary": "branch accepted",
                "review_findings": [],
                "send_back_guidance": [],
            }
        ]

    def get_repository_qa_report(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "status": "pass",
            "summary": "repository checks passed (5/5)",
            "checks": [
                {"name": "test_module_uniqueness", "status": "pass", "detail": "ok"},
            ],
            "config": {
                "max_python_file_lines": 2000,
                "command_working_directory": None,
                "command_checks": [],
                "domain_path_markers": ["domain"],
                "forbidden_domain_imports": [
                    "requests",
                    "httpx",
                ],
            },
        }

    def get_task_interventions(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return []

    def get_upward_review_chain(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "upward_review_chain",
            "version": 1,
            "overall_status": "blocked",
            "overall_summary": "upward review chain is blocked on module send-back evidence",
            "blocking_layer_ids": ["L4", "L3", "L2"],
            "layers": [
                {
                    "layer_id": "L4",
                    "role": "Planning/Contract Layer",
                    "review_kind": "verification",
                    "status": "blocked",
                    "summary": "planning verification is blocked",
                    "evidence": ["module delivery bundles reviewed: 1 (pass=0, fail=0, blocked=1)"],
                    "guidance": ["rerun the affected module bundle"],
                    "artifact_refs": [f"{mission_id}:module_delivery_bundle:B-1"],
                }
            ],
        }

    def get_runtime_health(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "severity": "warning",
            "summary": "runtime health=warning; pass=4, warn=1, fail=0",
            "checks": [
                {
                    "check_id": "state_file_present",
                    "status": "pass",
                    "severity": "healthy",
                    "detail": "state snapshot is present",
                },
                {
                    "check_id": "workspace_lifecycle_integrity",
                    "status": "warn",
                    "severity": "warning",
                    "detail": "workspace lifecycle requires manual resolution",
                },
            ],
            "primary_inspect_selector": "runtime-health",
            "suggested_inspect_selectors": ["runtime-health", "workspaces"],
            "suggested_queries": ["inspect runtime-health", "inspect workspaces"],
        }

    def get_runtime_layout(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "project_root": "/tmp/project",
            "state_root": "/tmp/project/.codemesh",
            "source_of_truth_keys": ["state_json"],
            "resume_read_order": ["state_json"],
            "primary_inspect_selector": "runtime-layout",
            "suggested_inspect_selectors": ["runtime-layout", "runtime-health"],
            "suggested_queries": ["inspect runtime-layout", "inspect runtime-health"],
            "entries": [
                {
                    "key": "state_json",
                    "path": f"/tmp/project/.codemesh/missions/{mission_id}/state.json",
                    "category": "source_of_truth",
                    "required_for_resume": True,
                }
            ],
        }

    def list_task_workspaces(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return deepcopy(self._workspace_entries[mission_id])

    def get_task_workspace(self, mission_id: str, task_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        for workspace in self.list_task_workspaces(mission_id):
            if workspace["task_id"] == task_id:
                return workspace
        raise MissionNotFoundError(f"workspace {task_id!r} not found")

    def recover_task_workspace(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        workspaces = self._workspace_entries[mission_id]
        for index, workspace in enumerate(workspaces):
            if workspace["task_id"] != task_id:
                continue
            if action == "retry":
                if workspace["metadata"].get("retry_safe") is not True:
                    raise MissionControlError(
                        f"workspace {task_id!r} is not recoverable via retry"
                    )
                updated = self._build_workspace_entry(
                    mission_id=mission_id,
                    task_id=task_id,
                    lifecycle_status="active",
                    workspace_exists=True,
                    recovery_action="open",
                    recommended_action="open_workspace",
                    recovery_hint=(
                        "workspace was reopened for retry from preserved context"
                    ),
                    comments=comments,
                    decided_by=decided_by,
                )
                workspaces[index] = updated
                return deepcopy(updated)
            if action == "cleanup":
                if workspace["metadata"].get("cleanup_safe") is not True:
                    raise MissionControlError(
                        f"workspace {task_id!r} is not recoverable via cleanup"
                    )
                updated = self._build_workspace_entry(
                    mission_id=mission_id,
                    task_id=task_id,
                    lifecycle_status="cleaned",
                    workspace_exists=False,
                    recovery_action="none",
                    recommended_action="retry_to_recreate",
                    recovery_hint="workspace has been cleaned after review",
                    comments=comments,
                    decided_by=decided_by,
                    finalized_reason="cleanup_completed",
                    terminal=True,
                )
                workspaces[index] = updated
                return deepcopy(updated)
            raise MissionControlError(f"unsupported workspace recovery action {action!r}")
        raise MissionNotFoundError(f"workspace {task_id!r} not found")

    def record_task_intervention(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        guidance: str | None = None,
        decided_by: str = "human_founder",
    ) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        branch_task_id = "B-1" if action == "abort_branch" else None
        waived_task_ids = (task_id,)
        blocked_task_ids = ("T-5",) if action == "abort_branch" else ()
        return {
            "task_id": task_id,
            "action": action,
            "branch_task_id": branch_task_id,
            "waived_task_ids": waived_task_ids,
            "blocked_task_ids": blocked_task_ids,
            "guidance": guidance,
            "decided_by": decided_by,
            "ready_for_gate_b": False,
            "gate_b_opened": False,
            "intervention_count": 1,
            "current_phase": "executing",
            "current_gate": None,
        }

    def get_patch(self, mission_id: str, task_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        if task_id != "T-1":
            raise MissionNotFoundError(f"patch {task_id!r} not found")
        return {
            "task_id": task_id,
            "patch_path": f"/tmp/{mission_id}/{task_id}.patch",
            "patch_empty": False,
            "patch_changed_files": ["src/app.py"],
            "content": "--- before\n+++ after\n-print('before')\n+print('after')\n",
        }

    def get_timeline(self, mission_id: str) -> list[MissionEvent]:
        self._ensure_exists(mission_id)
        return list(self._event_store.list_events(mission_id))

    def get_operations(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        status: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        operations = [
            {
                "mission_id": mission_id,
                "operation_id": 1,
                "module": "missions",
                "entity": "mission",
                "verb": "create",
                "event": "missions.mission.create",
                "status": "succeeded",
                "task_id": None,
                "gate_id": None,
                "trace_id": "trace-1",
                "span_id": "span-1",
                "parent_span_id": None,
                "details": {"requirement": "Build a user service"},
                "created_at": "2026-03-28T00:00:00Z",
            },
            {
                "mission_id": mission_id,
                "operation_id": 2,
                "module": "execution",
                "entity": "task",
                "verb": "run",
                "event": "execution.task.run",
                "status": "blocked",
                "task_id": "T-1",
                "gate_id": None,
                "trace_id": "trace-1",
                "span_id": "span-2",
                "parent_span_id": "span-1",
                "details": {"executor_failure_kind": "invalid_json"},
                "created_at": "2026-03-28T00:00:01Z",
            },
            {
                "mission_id": mission_id,
                "operation_id": 3,
                "module": "qa",
                "entity": "task",
                "verb": "evaluate",
                "event": "qa.task.evaluate",
                "status": "succeeded",
                "task_id": "T-1",
                "gate_id": None,
                "trace_id": "trace-1",
                "span_id": "span-3",
                "parent_span_id": "span-2",
                "details": {"verdict": "pass"},
                "created_at": "2026-03-28T00:00:02Z",
            },
        ]
        return [
            operation
            for operation in operations
            if (task_id is None or operation["task_id"] == task_id)
            and (status is None or operation["status"] == status)
            and (module is None or operation["module"] == module)
            and (trace_id is None or operation["trace_id"] == trace_id)
            and (span_id is None or operation["span_id"] == span_id)
            and (
                parent_span_id is None
                or operation["parent_span_id"] == parent_span_id
            )
        ]

    def get_operations_summary(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        operations = self.get_operations(
            mission_id,
            task_id=task_id,
            module=module,
            trace_id=trace_id,
        )
        counts = {
            "info": 0,
            "started": 0,
            "succeeded": 0,
            "failed": 0,
            "blocked": 0,
        }
        module_counts: dict[str, dict[str, int]] = {}
        for operation in operations:
            counts[operation["status"]] += 1
            module_bucket = module_counts.setdefault(
                operation["module"],
                {
                    "info": 0,
                    "started": 0,
                    "succeeded": 0,
                    "failed": 0,
                    "blocked": 0,
                },
            )
            module_bucket[operation["status"]] += 1
        latest_failure = next(
            (
                operation
                for operation in reversed(operations)
                if operation["status"] in {"failed", "blocked"}
            ),
            None,
        )
        return {
            "mission_id": mission_id,
            "total_count": len(operations),
            "info_count": counts["info"],
            "started_count": counts["started"],
            "succeeded_count": counts["succeeded"],
            "failed_count": counts["failed"],
            "blocked_count": counts["blocked"],
            "trace_count": len({item["trace_id"] for item in operations if item["trace_id"]}),
            "distinct_task_count": len(
                {item["task_id"] for item in operations if item["task_id"] is not None}
            ),
            "module_summaries": [
                {
                    "module": module_name,
                    "total_count": sum(bucket.values()),
                    "info_count": bucket["info"],
                    "started_count": bucket["started"],
                    "succeeded_count": bucket["succeeded"],
                    "failed_count": bucket["failed"],
                    "blocked_count": bucket["blocked"],
                    "trace_count": len(
                        {
                            item["trace_id"]
                            for item in operations
                            if item["module"] == module_name and item["trace_id"]
                        }
                    ),
                    "task_count": len(
                        {
                            item["task_id"]
                            for item in operations
                            if item["module"] == module_name and item["task_id"] is not None
                        }
                    ),
                }
                for module_name, bucket in sorted(module_counts.items())
            ],
            "trace_id": trace_id,
            "diagnosis": {
                "mission_id": mission_id,
                "severity": "critical" if latest_failure is not None else "healthy",
                "recommended_surface": (
                    "operation_trace_tree" if latest_failure is not None else "timeline"
                ),
                "reason": (
                    "latest blocked operation should be inspected through trace tree"
                    if latest_failure is not None
                    else "no failed or blocked operation detected in current summary scope"
                ),
                "latest_failure_event": (
                    latest_failure["event"] if latest_failure is not None else None
                ),
                "latest_trace_id": (
                    latest_failure["trace_id"] if latest_failure is not None else None
                ),
                "latest_task_id": (
                    latest_failure["task_id"] if latest_failure is not None else None
                ),
                "suggested_queries": [
                    "inspect operations-summary",
                    "inspect operations-traces",
                    "inspect operation-trace-tree --trace-id trace-1",
                ],
            },
        }

    def get_operations_diagnosis(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        summary = self.get_operations_summary(
            mission_id,
            task_id=task_id,
            module=module,
            trace_id=trace_id,
        )
        diagnosis = summary.get("diagnosis")
        if isinstance(diagnosis, dict):
            recommended_surface = diagnosis.get("recommended_surface")
            selector_map = {
                "timeline": ("timeline", ("timeline", "operations-summary")),
                "repository_qa_report": (
                    "repository-qa-report",
                    ("repository-qa-report", "operations-diagnosis", "operations-summary"),
                ),
                "execution_reports": (
                    "execution-reports",
                    ("execution-reports", "qa-reports", "operations-summary"),
                ),
                "operation_trace_tree": (
                    "operations-traces",
                    ("operations-traces", "operation-trace-tree", "operations-summary"),
                ),
                "governance": ("governance", ("governance", "proposals", "operations-summary")),
            }
            primary, suggested = selector_map.get(
                str(recommended_surface),
                ("timeline", ("timeline", "operations-summary")),
            )
            return {
                **diagnosis,
                "primary_inspect_selector": primary,
                "suggested_inspect_selectors": list(suggested),
            }
        return {
            "mission_id": mission_id,
            "severity": "info",
            "recommended_surface": "timeline",
            "reason": "diagnosis payload is not available",
            "latest_failure_event": None,
            "latest_trace_id": None,
            "latest_task_id": None,
            "primary_inspect_selector": "timeline",
            "suggested_inspect_selectors": ["timeline", "operations-summary"],
        }

    def get_operation_traces(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
    ) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        operations = self.get_operations(
            mission_id,
            task_id=task_id,
            module=module,
        )
        filtered = [item for item in operations if item["trace_id"] is not None]
        return [
            {
                "mission_id": mission_id,
                "trace_id": "trace-1",
                "root_span_id": "span-1",
                "root_event": "missions.mission.start",
                "root_status": "started",
                "latest_event": "qa.task.evaluate",
                "latest_status": "succeeded",
                "started_at": "2026-03-28T00:00:00Z",
                "ended_at": "2026-03-28T00:00:02Z",
                "total_count": len(filtered),
                "info_count": 0,
                "started_count": 1,
                "succeeded_count": 1,
                "failed_count": 0,
                "blocked_count": 1,
                "task_ids": ["T-1"],
                "module_summaries": [
                    {
                        "module": "execution",
                        "total_count": 1,
                        "info_count": 0,
                        "started_count": 0,
                        "succeeded_count": 0,
                        "failed_count": 0,
                        "blocked_count": 1,
                        "trace_count": 1,
                        "task_count": 1,
                    },
                    {
                        "module": "missions",
                        "total_count": 1,
                        "info_count": 0,
                        "started_count": 1,
                        "succeeded_count": 0,
                        "failed_count": 0,
                        "blocked_count": 0,
                        "trace_count": 1,
                        "task_count": 0,
                    },
                    {
                        "module": "qa",
                        "total_count": 1,
                        "info_count": 0,
                        "started_count": 0,
                        "succeeded_count": 1,
                        "failed_count": 0,
                        "blocked_count": 0,
                        "trace_count": 1,
                        "task_count": 1,
                    },
                ],
            }
        ]

    def get_operation_trace_tree(self, mission_id: str, trace_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        if trace_id != "trace-1":
            raise MissionNotFoundError(f"trace {trace_id!r} not found")
        return {
            "mission_id": mission_id,
            "trace_id": trace_id,
            "root_span_id": "span-1",
            "spans": [
                {
                    "mission_id": mission_id,
                    "trace_id": trace_id,
                    "span_id": "span-1",
                    "parent_span_id": None,
                    "event": "missions.mission.start",
                    "module": "missions",
                    "entity": "mission",
                    "verb": "start",
                    "status": "started",
                    "task_id": None,
                    "gate_id": None,
                    "created_at": "2026-03-28T00:00:00Z",
                    "child_span_ids": ["span-2"],
                    "details": {},
                },
                {
                    "mission_id": mission_id,
                    "trace_id": trace_id,
                    "span_id": "span-2",
                    "parent_span_id": "span-1",
                    "event": "execution.task.run",
                    "module": "execution",
                    "entity": "task",
                    "verb": "run",
                    "status": "blocked",
                    "task_id": "T-1",
                    "gate_id": None,
                    "created_at": "2026-03-28T00:00:01Z",
                    "child_span_ids": ["span-3"],
                    "details": {"executor_failure_kind": "invalid_json"},
                },
                {
                    "mission_id": mission_id,
                    "trace_id": trace_id,
                    "span_id": "span-3",
                    "parent_span_id": "span-2",
                    "event": "qa.task.evaluate",
                    "module": "qa",
                    "entity": "task",
                    "verb": "evaluate",
                    "status": "succeeded",
                    "task_id": "T-1",
                    "gate_id": None,
                    "created_at": "2026-03-28T00:00:02Z",
                    "child_span_ids": [],
                    "details": {"verdict": "pass"},
                },
            ],
        }

    def subscribe_events(self, mission_id: str):
        self._ensure_exists(mission_id)
        return self._event_store.subscribe(mission_id)

    def _append_event(self, mission_id: str, event_type: str, payload: dict[str, Any]) -> None:
        event = self._event_store.append(
            mission_id=mission_id,
            event_type=event_type,
            payload=payload,
        )
        self._events.setdefault(mission_id, []).append(event)

    def _artifact_library_items(self, mission_id: str) -> list[dict[str, Any]]:
        return [
            {
                "artifact_id": f"product_document:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "product_document",
                "title": "Product Document",
                "stage": "S1",
                "lineage_id": f"product_document:{mission_id}",
                "lineage_version": 1,
                "status": "superseded",
                "produced_by": "decision",
                "created_at": "2026-04-21T09:00:00Z",
            },
            {
                "artifact_id": f"product_document:{mission_id}:rev:1",
                "mission_id": mission_id,
                "artifact_type": "product_document",
                "title": "Product Document",
                "stage": "S1",
                "lineage_id": f"product_document:{mission_id}",
                "lineage_version": 2,
                "status": "current",
                "produced_by": "decision",
                "created_at": "2026-04-21T09:15:00Z",
            },
            {
                "artifact_id": f"architecture_document:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "architecture_document",
                "title": "Build a user service Architecture",
                "stage": "S2",
                "lineage_id": f"architecture_document:{mission_id}",
                "lineage_version": 1,
                "status": "current",
                "produced_by": "planning",
                "created_at": "2026-04-21T09:20:00Z",
            },
            {
                "artifact_id": f"gate_a_review_markdown:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "generic",
                "title": "Gate A Human Markdown",
                "stage": "S1",
                "lineage_id": f"gate_a_review_markdown:{mission_id}",
                "lineage_version": 1,
                "status": "current",
                "produced_by": "missions",
                "created_at": "2026-04-21T09:18:00Z",
            },
        ]

    def _artifact_detail_items(self, mission_id: str) -> list[dict[str, Any]]:
        return [
            {
                "artifact_id": f"product_document:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "product_document",
                "title": "Product Document",
                "lineage_id": f"product_document:{mission_id}",
                "lineage_version": 1,
                "current": False,
                "produced_by": "decision",
                "created_at": "2026-04-21T09:00:00Z",
                "content_format": "json",
                "content": {
                    "artifact_type": "product_document",
                    "title": "Build a user service",
                    "goal": "Build a user service",
                    "user_value": "Keep the first delivery auditable.",
                    "recommended_modules": ["app"],
                },
            },
            {
                "artifact_id": f"product_document:{mission_id}:rev:1",
                "mission_id": mission_id,
                "artifact_type": "product_document",
                "title": "Product Document",
                "lineage_id": f"product_document:{mission_id}",
                "lineage_version": 2,
                "current": True,
                "produced_by": "decision",
                "created_at": "2026-04-21T09:15:00Z",
                "content_format": "json",
                "content": {
                    "artifact_type": "product_document",
                    "title": "Build a user service",
                    "goal": "Build a user service",
                    "user_value": "Keep the first delivery auditable and small.",
                    "recommended_modules": ["app", "api"],
                },
            },
            {
                "artifact_id": f"architecture_document:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "architecture_document",
                "title": "Build a user service Architecture",
                "lineage_id": f"architecture_document:{mission_id}",
                "lineage_version": 1,
                "current": True,
                "produced_by": "planning",
                "created_at": "2026-04-21T09:20:00Z",
                "content_format": "json",
                "content": self.get_architecture_document(mission_id),
            },
            {
                "artifact_id": f"gate_a_review_markdown:{mission_id}",
                "mission_id": mission_id,
                "artifact_type": "generic",
                "title": "Gate A Human Markdown",
                "lineage_id": f"gate_a_review_markdown:{mission_id}",
                "lineage_version": 1,
                "current": True,
                "produced_by": "missions",
                "created_at": "2026-04-21T09:18:00Z",
                "content_format": "markdown",
                "content": {
                    "gate": "gate_a",
                    "format": "markdown",
                    "view": "human",
                    "markdown": (
                        "# Gate A Review\n\n"
                        "## Decision\n"
                        "- Keep the first delivery auditable and small.\n"
                    ),
                },
            },
        ]

    def _record_payload(
        self,
        mission_id: str,
        *,
        requirement: str | None = None,
        module: str | None = None,
        planning_modules: tuple[str, ...] | None = None,
        planning_template: str | None = None,
    ) -> dict[str, Any]:
        mission = self._missions[mission_id]
        return {
            "mission_snapshot": mission,
            "raw_request": requirement or "Build a user service",
            "planning_modules": list(planning_modules or mission.get("planning_modules", ())),
            "planning_template": planning_template or mission.get("planning_template"),
            "acceptance_summary": {
                "accepted": mission["status"] == "completed",
                "criteria": ["qa pass"],
            },
            "governance_summary": self._governance_summaries[mission_id],
            "artifact_refs": self.get_artifact_refs(mission_id),
            "task_interventions": self.get_task_interventions(mission_id),
            "module": module,
        }

    def _ensure_exists(self, mission_id: str) -> None:
        if mission_id not in self._missions:
            raise MissionNotFoundError(f"mission {mission_id!r} not found")

    def _build_workspace_entry(
        self,
        *,
        mission_id: str,
        task_id: str,
        lifecycle_status: str,
        workspace_exists: bool,
        recovery_action: str,
        recommended_action: str,
        recovery_hint: str,
        comments: str | None = None,
        decided_by: str | None = None,
        retry_safe: bool = False,
        cleanup_safe: bool = False,
        recovery_state: str | None = None,
        finalized_reason: str | None = None,
        terminal: bool = False,
    ) -> dict[str, Any]:
        metadata = {
            "lifecycle_status": lifecycle_status,
            "workspace_exists": workspace_exists,
            "workspace_mode": "copy",
            "recovery_action": recovery_action,
            "recovery_state": recovery_state or "live",
            "retry_safe": retry_safe,
            "cleanup_safe": cleanup_safe,
            "manual_resolution_required": False,
            "terminal": terminal,
            "finalized_reason": finalized_reason,
        }
        if comments is not None:
            metadata["recovery_comments"] = comments
        if decided_by is not None:
            metadata["recovered_by"] = decided_by
        return {
            "task_id": task_id,
            "workspace_path": f"/tmp/{mission_id}/workspaces/{task_id}",
            "lifecycle_status": lifecycle_status,
            "recovery_action": recovery_action,
            "recommended_action": recommended_action,
            "recovery_hint": recovery_hint,
            "retry_safe": retry_safe,
            "cleanup_safe": cleanup_safe,
            "metadata": metadata,
        }


class FakeRuntime:
    def __init__(
        self,
        mission_control_service: FakeMissionService | None = None,
        *,
        project_root: str | Path | None = None,
    ) -> None:
        self.mission_control_service = mission_control_service
        self.project_root = Path(project_root or ".").resolve()
