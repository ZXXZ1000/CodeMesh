from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient

from codemesh.api import MissionNotFoundError, create_app
from codemesh.api.app import _build_sse_messages, _stream_sse_messages
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionEvent, MissionEventStore


class FakeMissionService:
    def __init__(self) -> None:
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
        self._event_store = MissionEventStore()
        for mission_id, events in self._events.items():
            self._event_store.restore(mission_id, tuple(events))

    def create_mission(
        self,
        requirement: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        planning_modules = modules or ((module,) if module is not None else ())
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

    def list_task_workspaces(self, mission_id: str) -> list[dict[str, Any]]:
        self._ensure_exists(mission_id)
        return [
            {
                "task_id": "T-1",
                "workspace_path": f"/tmp/{mission_id}/workspaces/T-1",
                "metadata": {
                    "lifecycle_status": "active",
                    "workspace_exists": True,
                    "workspace_mode": "copy",
                },
            },
            {
                "task_id": "T-2",
                "workspace_path": f"/tmp/{mission_id}/workspaces/T-2",
                "metadata": {
                    "lifecycle_status": "cleaned",
                    "workspace_exists": False,
                    "workspace_mode": "copy",
                    "finalized_reason": "cleanup_completed",
                },
            },
        ]

    def get_task_workspace(self, mission_id: str, task_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
        for workspace in self.list_task_workspaces(mission_id):
            if workspace["task_id"] == task_id:
                return workspace
        raise MissionNotFoundError(f"workspace {task_id!r} not found")

    def get_patch(self, mission_id: str, task_id: str) -> dict[str, Any]:
        self._ensure_exists(mission_id)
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
    ) -> dict[str, Any]:
        mission = self._missions[mission_id]
        return {
            "mission_snapshot": mission,
            "raw_request": requirement or "Build a user service",
            "planning_modules": list(planning_modules or mission.get("planning_modules", ())),
            "acceptance_summary": {
                "accepted": mission["status"] == "completed",
                "criteria": ["qa pass"],
            },
            "governance_summary": self._governance_summaries[mission_id],
            "artifact_refs": self.get_artifact_refs(mission_id),
            "module": module,
        }

    def _ensure_exists(self, mission_id: str) -> None:
        if mission_id not in self._missions:
            raise MissionNotFoundError(f"mission {mission_id!r} not found")


class FakeRuntime:
    def __init__(self, mission_control_service: FakeMissionService | None = None) -> None:
        self.mission_control_service = mission_control_service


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
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.post(
        "/api/v1/missions",
        json={"requirement": "Build a user service", "module": "api"},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["mission_id"] == "mission-002"
    assert payload["phase"] == "gate_a_pending"
    assert payload["current_gate"] == "gate_a"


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


def test_gate_packet_endpoint_returns_serialized_review_package() -> None:
    client = TestClient(create_app(runtime=FakeRuntime(FakeMissionService())))

    response = client.get("/api/v1/missions/mission-001/gates/gate_a")

    assert response.status_code == 200
    payload = response.json()["payload"]
    assert payload["gate"] == "gate_a"
    assert payload["review_package"]["brief"]["artifact_type"] == "mission_brief"
    assert payload["review_package"]["cards"][0]["role"] == "scout"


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
    operations_response = client.get("/api/v1/missions/mission-001/operations")
    operations_summary_response = client.get("/api/v1/missions/mission-001/operations/summary")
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
    assert operations_response.status_code == 200
    assert operations_response.json()["payload"][0]["event"] == "missions.mission.create"
    assert operations_summary_response.status_code == 200
    assert operations_summary_response.json()["payload"]["total_count"] == 3
    assert operations_summary_response.json()["payload"]["trace_count"] == 1
    assert operation_traces_response.status_code == 200
    assert operation_traces_response.json()["payload"][0]["trace_id"] == "trace-1"
    assert operation_trace_tree_response.status_code == 200
    assert operation_trace_tree_response.json()["payload"]["root_span_id"] == "span-1"
    assert filtered_operations_response.status_code == 200
    assert filtered_operations_response.json()["payload"][0]["status"] == "blocked"
    assert operations_summary_response.status_code == 200
    assert operations_summary_response.json()["payload"]["total_count"] == 3
    assert workspaces_response.status_code == 200
    assert workspaces_response.json()["payload"][1]["metadata"]["workspace_exists"] is False
    assert workspace_response.status_code == 200
    assert workspace_response.json()["payload"]["task_id"] == "T-1"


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
