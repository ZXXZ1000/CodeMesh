from __future__ import annotations

import inspect
import subprocess
from collections.abc import Callable
from pathlib import Path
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
        plan_template: str | None = None,
    ) -> Any:
        """Create or run a mission from the requirement and return a serializable result."""

    def decide_gate(self, mission_id: str, decision: GateDecision) -> Any:
        """Apply a gate decision and return the updated mission payload."""

    def list_missions(self) -> list[Any]:
        """Return a serializable list of mission snapshots or summaries."""

    def get_mission(self, mission_id: str) -> Any:
        """Return a serializable mission detail payload."""

    def get_stage_statuses(self, mission_id: str) -> Any:
        """Return the front-end stage rail summary for one mission."""

    def list_approvals(
        self,
        *,
        status: str | None = None,
        mission_id: str | None = None,
    ) -> Any:
        """Return front-end approval inbox items."""

    def get_approval(self, approval_id: str) -> Any:
        """Return one approval detail payload."""

    def get_execution_summary(self, mission_id: str) -> Any:
        """Return the front-end execution summary for one mission."""

    def get_integrity_summary(self, mission_id: str) -> Any:
        """Return the front-end integrity summary for one mission."""

    def list_artifact_library(
        self,
        mission_id: str,
        *,
        artifact_type: str | None = None,
    ) -> Any:
        """Return the front-end artifact library list for one mission."""

    def get_artifact_detail(self, artifact_id: str) -> Any:
        """Return one artifact detail payload."""

    def get_artifact_versions(self, artifact_id: str) -> Any:
        """Return the version lineage payload for one artifact."""

    def export_artifact(self, artifact_id: str, *, format: str = "json") -> Any:
        """Return an exported artifact payload in a user-consumable format."""

    def get_artifact_diff(
        self,
        artifact_id: str,
        *,
        from_version: int | None = None,
        to_version: int | None = None,
    ) -> Any:
        """Return a version diff payload for one artifact lineage."""

    def get_reviews_summary(self, mission_id: str) -> Any:
        """Return the front-end review summary for one mission."""

    def get_strategic_validation(self, mission_id: str) -> Any:
        """Return the front-end strategic validation summary for one mission."""

    def delete_mission(self, mission_id: str) -> Any:
        """Delete one mission and return a serializable deletion payload."""

    def get_gate_packet(self, mission_id: str, gate_name: Any) -> Any:
        """Return the serialized review package for a specific gate."""

    def get_brief(self, mission_id: str) -> Any:
        """Return the mission brief payload."""

    def get_goal_brief(self, mission_id: str) -> Any:
        """Return the goal brief payload derived from the mission brief."""

    def get_organization_blueprint(self) -> Any:
        """Return the runtime organization blueprint and role contract tree."""

    def get_product_document(self, mission_id: str) -> Any:
        """Return the converged product document payload for Gate A review."""

    def get_architecture_document(self, mission_id: str) -> Any:
        """Return the approved architecture document payload after Gate A approval."""

    def get_product_execution_mapping(self, mission_id: str) -> Any:
        """Return the Gate B product-to-execution traceability payload."""

    def get_cards(self, mission_id: str) -> Any:
        """Return the serialized viewpoint cards payload."""

    def get_option_memo(self, mission_id: str) -> Any:
        """Return the option memo payload."""

    def get_brainstorm_markdown(self, mission_id: str) -> Any:
        """Return the human-readable brainstorm markdown for a mission."""

    def get_gate_markdown(self, mission_id: str, gate_name: Any) -> Any:
        """Return the human-readable markdown for a gate review package."""

    def get_gate_markdown_audit(self, mission_id: str, gate_name: Any) -> Any:
        """Return the audit markdown for a gate review package."""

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

    def get_module_delivery_bundles(self, mission_id: str) -> Any:
        """Return serialized module delivery bundles."""

    def get_repository_qa_report(self, mission_id: str) -> Any:
        """Return the serialized repository qa report."""

    def get_task_interventions(self, mission_id: str) -> Any:
        """Return serialized task intervention records for a mission."""

    def get_upward_review_chain(self, mission_id: str) -> Any:
        """Return the serialized L4/L3/L2 upward review chain for a mission."""

    def get_runtime_health(self, mission_id: str) -> Any:
        """Return runtime/state consistency diagnostics for one mission."""

    def get_runtime_layout(self, mission_id: str) -> Any:
        """Return runtime directory truth-source/derived-source layout for one mission."""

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

    def recover_task_workspace(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        comments: str | None = None,
        decided_by: str = "human_founder",
    ) -> Any:
        """Apply a workspace recovery action and return a serializable payload."""

    def record_task_intervention(
        self,
        mission_id: str,
        task_id: str,
        *,
        action: str,
        guidance: str | None = None,
        decided_by: str = "human_founder",
    ) -> Any:
        """Record task intervention semantics at mission level and return payload."""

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


_WORKSPACE_RECOVERY_METHOD_NAMES = (
    "recover_task_workspace",
    "recover_workspace",
    "apply_workspace_recovery",
)
_TASK_INTERVENTION_METHOD_NAMES = (
    "record_task_intervention",
    "intervene_task",
)


def invoke_workspace_recovery(
    service: MissionApiService,
    mission_id: str,
    task_id: str,
    *,
    action: str,
    comments: str | None = None,
    decided_by: str = "human_founder",
) -> Any:
    for method_name in _WORKSPACE_RECOVERY_METHOD_NAMES:
        candidate = getattr(service, method_name, None)
        if callable(candidate):
            result = _call_workspace_recovery_method(
                candidate,
                mission_id=mission_id,
                task_id=task_id,
                action=action,
                comments=comments,
                decided_by=decided_by,
            )
            return _normalize_workspace_recovery_payload(
                service,
                mission_id=mission_id,
                task_id=task_id,
                result=result,
            )
    raise MissionServiceUnavailableError(
        "mission_control_service does not expose a workspace recovery method"
    )


_BRAINSTORM_MARKDOWN_METHOD_NAMES = (
    "get_brainstorm_markdown",
    "get_brainstorm_doc",
    "get_brainstorm_document",
)
_GATE_MARKDOWN_METHOD_NAMES = (
    "get_gate_markdown",
    "get_gate_review_markdown",
    "get_gate_doc",
)
_GATE_AUDIT_MARKDOWN_METHOD_NAMES = (
    "get_gate_markdown_audit",
    "get_gate_review_markdown_audit",
    "get_gate_audit_doc",
)


def invoke_brainstorm_markdown(
    service: MissionApiService,
    mission_id: str,
) -> str:
    return _invoke_markdown_method(
        service,
        method_names=_BRAINSTORM_MARKDOWN_METHOD_NAMES,
        positional_args=(mission_id,),
        unavailable_message=(
            "brainstorm markdown is not available for this mission/runtime yet; "
            "run 'inspect targets' for supported selectors"
        ),
    )


def invoke_gate_markdown(
    service: MissionApiService,
    mission_id: str,
    gate_name: Any,
) -> str:
    return _invoke_markdown_method(
        service,
        method_names=_GATE_MARKDOWN_METHOD_NAMES,
        positional_args=(mission_id, gate_name),
        unavailable_message=(
            "gate markdown is not available for this mission/runtime yet; "
            "run 'inspect targets' for supported selectors"
        ),
    )


def invoke_gate_markdown_audit(
    service: MissionApiService,
    mission_id: str,
    gate_name: Any,
) -> str:
    return _invoke_markdown_method(
        service,
        method_names=_GATE_AUDIT_MARKDOWN_METHOD_NAMES,
        positional_args=(mission_id, gate_name),
        unavailable_message=(
            "gate audit markdown is not available for this mission/runtime yet; "
            "run 'inspect targets' for supported selectors"
        ),
    )


def _invoke_markdown_method(
    service: MissionApiService,
    *,
    method_names: tuple[str, ...],
    positional_args: tuple[Any, ...],
    unavailable_message: str,
) -> str:
    for method_name in method_names:
        candidate = getattr(service, method_name, None)
        if callable(candidate):
            return _normalize_markdown_payload(candidate(*positional_args))
    raise MissionControlError(unavailable_message)


def _normalize_markdown_payload(result: Any) -> str:
    payload = _to_payload(result)
    if isinstance(payload, str):
        normalized = payload.strip()
        if normalized:
            return normalized
    if isinstance(payload, dict):
        for key in ("markdown", "content", "document"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    raise MissionControlError(
        "markdown artifact payload is invalid; expected raw markdown text or a markdown field"
    )


def _to_payload(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, tuple):
        return [_to_payload(item) for item in value]
    if isinstance(value, list):
        return [_to_payload(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_payload(item) for key, item in value.items()}
    return value


def _call_workspace_recovery_method(
    method: Callable[..., Any],
    *,
    mission_id: str,
    task_id: str,
    action: str,
    comments: str | None,
    decided_by: str,
) -> Any:
    parameters = inspect.signature(method).parameters
    positional_args: list[Any] = [mission_id, task_id]
    keyword_args: dict[str, Any] = {}
    if "action" in parameters:
        keyword_args["action"] = action
    else:
        positional_args.append(action)
    if "comments" in parameters:
        keyword_args["comments"] = comments
    if "decided_by" in parameters:
        keyword_args["decided_by"] = decided_by
    return method(*positional_args, **keyword_args)


def _normalize_workspace_recovery_payload(
    service: MissionApiService,
    *,
    mission_id: str,
    task_id: str,
    result: Any,
) -> Any:
    if _workspace_payload_is_complete(result):
        return result
    workspace_reader = getattr(service, "get_task_workspace", None)
    if not callable(workspace_reader):
        return result
    workspace_payload = workspace_reader(mission_id, task_id)
    if _workspace_payload_is_complete(workspace_payload):
        return workspace_payload
    return result


def invoke_task_intervention(
    service: MissionApiService,
    mission_id: str,
    task_id: str,
    *,
    action: str,
    guidance: str | None = None,
    patch_content: str | None = None,
    decided_by: str = "human_founder",
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    service.get_mission(mission_id)

    if action == "retry_with_guidance":
        workspace_payload = invoke_workspace_recovery(
            service,
            mission_id,
            task_id,
            action="retry",
            comments=guidance,
            decided_by=decided_by,
        )
        intervention_payload = _record_task_intervention_if_supported(
            service,
            mission_id=mission_id,
            task_id=task_id,
            action=action,
            guidance=guidance,
            decided_by=decided_by,
        )
        return {
            "task_id": task_id,
            "action": action,
            "guidance": guidance,
            "workspace": workspace_payload,
            "intervention": intervention_payload,
        }

    if action == "manual_fix":
        if patch_content is None or not patch_content.strip():
            raise MissionControlError("manual_fix requires non-empty patch_content")
        if project_root is None:
            raise MissionControlError("manual_fix requires project_root")
        resolved_root = Path(project_root).expanduser().resolve()
        if not (resolved_root / ".git").exists():
            raise MissionControlError("manual_fix requires project_root to be a git repository")
        completed = subprocess.run(
            ("git", "-C", str(resolved_root), "apply", "--whitespace=nowarn", "-"),
            check=False,
            input=patch_content,
            text=True,
            capture_output=True,
        )
        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            if not detail:
                detail = "git apply failed"
            raise MissionControlError(detail)
        return {
            "task_id": task_id,
            "action": action,
            "result": "patch_applied",
            "project_root": str(resolved_root),
        }

    if action in {"skip", "abort_branch"}:
        workspace_payload = invoke_workspace_recovery(
            service,
            mission_id,
            task_id,
            action="cleanup",
            comments=guidance,
            decided_by=decided_by,
        )
        intervention_payload = _record_task_intervention_if_supported(
            service,
            mission_id=mission_id,
            task_id=task_id,
            action=action,
            guidance=guidance,
            decided_by=decided_by,
        )
        result = "task_skipped" if action == "skip" else "branch_abort_recorded"
        return {
            "task_id": task_id,
            "action": action,
            "guidance": guidance,
            "result": result,
            "workspace": workspace_payload,
            "intervention": intervention_payload,
        }

    raise MissionControlError(f"unsupported task intervention action {action!r}")


def _workspace_payload_is_complete(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    required_fields = {
        "lifecycle_status",
        "recommended_action",
        "recovery_hint",
    }
    return required_fields.issubset(payload)


def _record_task_intervention_if_supported(
    service: MissionApiService,
    *,
    mission_id: str,
    task_id: str,
    action: str,
    guidance: str | None,
    decided_by: str,
) -> dict[str, Any] | None:
    for method_name in _TASK_INTERVENTION_METHOD_NAMES:
        candidate = getattr(service, method_name, None)
        if not callable(candidate):
            continue
        return _call_task_intervention_method(
            candidate,
            mission_id=mission_id,
            task_id=task_id,
            action=action,
            guidance=guidance,
            decided_by=decided_by,
        )
    return None


def _call_task_intervention_method(
    method: Callable[..., Any],
    *,
    mission_id: str,
    task_id: str,
    action: str,
    guidance: str | None,
    decided_by: str,
) -> dict[str, Any]:
    parameters = inspect.signature(method).parameters
    positional_args: list[Any] = [mission_id, task_id]
    keyword_args: dict[str, Any] = {}
    if "action" in parameters:
        keyword_args["action"] = action
    else:
        positional_args.append(action)
    if "guidance" in parameters:
        keyword_args["guidance"] = guidance
    if "decided_by" in parameters:
        keyword_args["decided_by"] = decided_by
    payload = method(*positional_args, **keyword_args)
    if isinstance(payload, dict):
        return payload
    return {"result": payload}


__all__ = [
    "MissionApiError",
    "MissionApiService",
    "MissionControlError",
    "MissionNotFoundError",
    "MissionRuntime",
    "MissionServiceUnavailableError",
    "invoke_gate_markdown",
    "invoke_gate_markdown_audit",
    "invoke_task_intervention",
    "invoke_workspace_recovery",
]
