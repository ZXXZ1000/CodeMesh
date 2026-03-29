from __future__ import annotations

import asyncio
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from codemesh.api import MissionNotFoundError, create_app
from codemesh.api.app import _build_sse_messages, _stream_sse_messages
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
                "brief": self.get_brief(mission_id),
                "option_memo": self.get_option_memo(mission_id),
                "cards": self.get_cards(mission_id),
            }
            return payload
        if gate_name == GateName.GATE_B:
            payload["review_package"] = {
                "brief": self.get_brief(mission_id),
                "option_memo": self.get_option_memo(mission_id),
                "task_tree": self.get_task_tree(mission_id),
                "execution_reports": self.get_execution_reports(mission_id),
                "qa_reports": self.get_qa_reports(mission_id),
                "branch_acceptance_reports": self.get_branch_acceptance_reports(mission_id),
                "repository_qa_report": self.get_repository_qa_report(mission_id),
                "acceptance": self.get_acceptance(mission_id),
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

    def get_cards(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"role": "scout", "summary": "prefer typed boundaries"}]

    def get_option_memo(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "artifact_type": "option_memo",
            "recommended_option": "service_first_contract_slice",
            "modules": ["app", "api"],
        }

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
            "viewpoint_cards_id": f"viewpoint_cards:{mission_id}",
            "option_memo_id": f"option_memo:{mission_id}",
            "task_tree_id": f"{mission_id}:task_tree",
            "task_contract_ids": (f"{mission_id}:task_contract:T-1",),
            "execution_report_ids": (f"{mission_id}:execution_report:T-1",),
            "qa_report_ids": (f"{mission_id}:qa_report:T-1",),
            "repository_qa_report_id": f"{mission_id}:repository_qa_report",
        }

    def get_task_tree(self, mission_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        return {
            "mission_id": mission_id,
            "nodes": [{"task_id": "T-1", "name": "bootstrap slice", "node_type": "leaf"}],
        }

    def get_task_contracts(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "title": "bootstrap slice"}]

    def get_execution_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "status": "succeeded"}]

    def get_qa_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"task_id": "T-1", "status": "pass"}]

    def get_branch_acceptance_reports(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [{"branch_task_id": "B-1", "status": "pass"}]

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


def test_create_mission_endpoint_runs_with_injected_service() -> None:
    service = FakeMissionService()
    client = TestClient(create_app(runtime=FakeRuntime(service)))

    response = client.post(
        "/api/v1/missions",
        json={
            "requirement": "Build a user service",
            "module": "api",
            "plan_template": "cli_tool",
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["mission_id"] == "mission-002"
    assert payload["phase"] == "gate_a_pending"
    assert payload["current_gate"] == "gate_a"
    assert service.last_create_request is not None
    assert service.last_create_request["plan_template"] == PlanTemplate.CLI_TOOL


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
    assert payload["review_package"]["brief"]["artifact_type"] == "mission_brief"
    assert payload["review_package"]["cards"][0]["role"] == "scout"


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
    assert cards_response.status_code == 200
    assert cards_response.json()["payload"][0]["role"] == "scout"
    assert memo_response.status_code == 200
    assert memo_response.json()["payload"]["artifact_type"] == "option_memo"
    assert acceptance_response.status_code == 200
    assert acceptance_response.json()["payload"]["accepted"] is True
    assert artifact_refs_response.status_code == 200
    assert artifact_refs_response.json()["payload"]["task_tree_id"] == "mission-001:task_tree"
    assert task_tree_response.status_code == 200
    assert task_tree_response.json()["payload"]["nodes"][0]["task_id"] == "T-1"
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
    assert payload["task_interventions"] == []
    assert payload["workspace"]["task_id"] == "T-1"
    assert payload["patch"]["task_id"] == "T-1"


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
    assert payload["review_package"]["brief"]["artifact_type"] == "mission_brief"
    assert payload["artifact_refs"]["mission_brief_id"] == "mission_brief:mission-001"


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


def test_build_sse_messages_supports_replay_and_snapshot_fallback() -> None:
    service = FakeMissionService()
    timeline = service.get_timeline("mission-001")

    replay_messages = _build_sse_messages(
        service=service,
        mission_id="mission-001",
        timeline=timeline,
        last_event_id="1",
    )
    snapshot_messages = _build_sse_messages(
        service=service,
        mission_id="mission-001",
        timeline=timeline,
        last_event_id="999",
    )

    assert "event: gate:pending" in replay_messages[0]
    assert "event: mission:snapshot" in snapshot_messages[0]


def test_stream_sse_messages_emits_live_events_after_replay() -> None:
    service = FakeMissionService()

    class FakeStreamingRequest:
        async def is_disconnected(self) -> bool:
            return False

    async def collect() -> str:
        stream = _stream_sse_messages(
            service=service,
            mission_id="mission-001",
            request=FakeStreamingRequest(),
            last_event_id="2",
        )

        async def publish() -> None:
            await asyncio.sleep(0.05)
            service._append_event(
                "mission-001",
                "task:execution_completed",
                {"task_id": "T-1", "status": "succeeded"},
            )

        publisher = asyncio.create_task(publish())
        message = await stream.__anext__()
        await publisher
        await stream.aclose()
        return message

    payload = asyncio.run(collect())

    assert "event: task:execution_completed" in payload


def test_gate_decision_endpoint_advances_mission() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))
    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]

    gate_a_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={"action": "approve"},
    )
    gate_b_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_b/decision",
        json={"action": "approve"},
    )

    assert gate_a_response.status_code == 200
    assert gate_a_response.json()["phase"] == "gate_b_pending"
    assert gate_a_response.json()["current_gate"] == "gate_b"
    assert gate_b_response.status_code == 200
    assert gate_b_response.json()["phase"] == "completed"
    assert gate_b_response.json()["status"] == "completed"


def test_mission_not_found_returns_404() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-missing")

    assert response.status_code == 404


def test_default_app_wires_runtime_mission_control_service() -> None:
    client = TestClient(create_app())

    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    assert create_response.status_code == 201

    mission_id = create_response.json()["mission_id"]
    assert create_response.json()["phase"] == "gate_a_pending"

    response = client.get(f"/api/v1/missions/{mission_id}/brief")

    assert response.status_code == 200
    assert response.json()["payload"]["artifact_type"] == "mission_brief"

    gate_a_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={"action": "approve"},
    )
    assert gate_a_response.status_code == 200
    assert gate_a_response.json()["phase"] == "gate_b_pending"

    gate_b_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_b/decision",
        json={"action": "approve"},
    )
    assert gate_b_response.status_code == 200
    assert gate_b_response.json()["phase"] == "completed"

    task_tree_response = client.get(f"/api/v1/missions/{mission_id}/task-tree")

    assert task_tree_response.status_code == 200
    assert len(task_tree_response.json()["payload"]["nodes"]) >= 1


def test_default_app_gate_a_revise_rebuilds_decision_bundle() -> None:
    client = TestClient(create_app())

    create_response = client.post("/api/v1/missions", json={"requirement": "Build a user service"})
    mission_id = create_response.json()["mission_id"]

    revise_response = client.post(
        f"/api/v1/missions/{mission_id}/gates/gate_a/decision",
        json={
            "action": "revise",
            "comments": "Add governance policy review and execution workspace tracing.",
        },
    )
    memo_response = client.get(f"/api/v1/missions/{mission_id}/option-memo")

    assert revise_response.status_code == 200
    assert revise_response.json()["phase"] == "gate_a_pending"
    assert revise_response.json()["current_gate"] == "gate_a"
    assert memo_response.status_code == 200
    assert memo_response.json()["payload"]["modules"] == ["app", "api", "execution", "governance"]


def test_runtime_without_mission_control_service_returns_503() -> None:
    client = TestClient(create_app(runtime=FakeRuntime()))

    response = client.get("/api/v1/missions")

    assert response.status_code == 503
    assert "mission_control_service" in response.json()["detail"]
