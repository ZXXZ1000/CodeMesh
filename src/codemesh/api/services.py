from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from codemesh.gates import GateDecision
from codemesh.missions import (
    MissionControlError as MissionControlError,
)
from codemesh.missions import (
    MissionNotFoundError as MissionNotFoundError,
)


class MissionApiError(RuntimeError):
    """Base error for API adapter dependencies."""


class MissionServiceUnavailableError(MissionApiError):
    """Raised when the app has no mission query service wired in yet."""


@runtime_checkable
class MissionApiService(Protocol):
    def create_mission(
        self,
        requirement: str,
        module: str | None = None,
        modules: tuple[str, ...] | None = None,
    ) -> Any:
        """Create or run a mission from the requirement and return a serializable result."""

    def decide_gate(self, mission_id: str, decision: GateDecision) -> Any:
        """Apply a gate decision and return the updated mission payload."""

    def list_missions(self) -> list[Any]:
        """Return a serializable list of mission snapshots or summaries."""

    def get_mission(self, mission_id: str) -> Any:
        """Return a serializable mission detail payload."""

    def get_gate_packet(self, mission_id: str, gate_name: Any) -> Any:
        """Return the serialized review package for a specific gate."""

    def get_brief(self, mission_id: str) -> Any:
        """Return the mission brief payload."""

    def get_cards(self, mission_id: str) -> Any:
        """Return the serialized viewpoint cards payload."""

    def get_option_memo(self, mission_id: str) -> Any:
        """Return the option memo payload."""

    def get_acceptance(self, mission_id: str) -> Any:
        """Return the mission acceptance payload."""

    def get_governance(self, mission_id: str) -> Any:
        """Return the mission governance summary."""

    def get_decision_log(self, mission_id: str) -> Any:
        """Return the mission decision log."""

    def get_failure_registry(self, mission_id: str) -> Any:
        """Return the mission failure registry."""

    def get_proposals(self, mission_id: str) -> Any:
        """Return the mission governance proposals."""

    def get_artifact_refs(self, mission_id: str) -> Any:
        """Return the mission-level artifact reference set."""

    def get_task_tree(self, mission_id: str) -> Any:
        """Return the serialized task tree."""

    def get_task_contracts(self, mission_id: str) -> Any:
        """Return serialized task contracts."""

    def get_execution_reports(self, mission_id: str) -> Any:
        """Return serialized execution reports."""

    def get_qa_reports(self, mission_id: str) -> Any:
        """Return serialized qa reports."""

    def get_branch_acceptance_reports(self, mission_id: str) -> Any:
        """Return serialized branch acceptance reports."""

    def get_repository_qa_report(self, mission_id: str) -> Any:
        """Return the serialized repository qa report."""

    def get_operations(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        status: Any | None = None,
        module: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> Any:
        """Return serialized observability records for a mission."""

    def get_operations_summary(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
        trace_id: str | None = None,
    ) -> Any:
        """Return serialized observability summary counters for a mission."""

    def get_operation_traces(
        self,
        mission_id: str,
        *,
        task_id: str | None = None,
        module: str | None = None,
    ) -> Any:
        """Return serialized trace-level summaries for a mission."""

    def get_operation_trace_tree(self, mission_id: str, trace_id: str) -> Any:
        """Return the serialized span tree for a trace."""

    def list_task_workspaces(self, mission_id: str) -> Any:
        """Return serialized workspace lifecycle entries for a mission."""

    def get_task_workspace(self, mission_id: str, task_id: str) -> Any:
        """Return the serialized workspace payload for a task."""

    def get_patch(self, mission_id: str, task_id: str) -> Any:
        """Return the serialized patch payload for a task execution artifact."""

    def subscribe_events(self, mission_id: str) -> Any:
        """Subscribe to live mission events after the initial timeline replay."""

    def get_timeline(self, mission_id: str) -> Any:
        """Return serialized mission timeline events."""

    def decide_proposal(
        self,
        mission_id: str,
        proposal_id: str,
        *,
        action: Any,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> Any:
        """Apply a Gate C proposal decision and return the updated mission payload."""


@runtime_checkable
class MissionRuntime(Protocol):
    mission_control_service: MissionApiService


__all__ = [
    "MissionApiError",
    "MissionApiService",
    "MissionControlError",
    "MissionNotFoundError",
    "MissionRuntime",
    "MissionServiceUnavailableError",
]
