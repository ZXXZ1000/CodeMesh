from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from typing import Any

from codemesh.app import CodeMeshRuntime
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionArtifactError, MissionControlError, MissionControlService


@dataclass(slots=True, frozen=True)
class TuiViewModel:
    mission_id: str
    phase: str
    status: str
    current_gate: str | None
    sidebar_text: str
    main_title: str
    main_text: str
    actions_text: str


@dataclass(slots=True, frozen=True)
class TuiCommandResult:
    command: str
    output: str
    view: TuiViewModel
    exit_requested: bool = False


@dataclass(slots=True)
class CodeMeshTuiPresenter:
    runtime: CodeMeshRuntime
    mission_id: str
    focused_inspect_args: tuple[str, ...] | None = None
    watch_mode: bool = False

    @property
    def _service(self) -> MissionControlService:
        return self.runtime.mission_control_service

    def build_view(self) -> TuiViewModel:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        current_gate = mission.current_gate.value if mission.current_gate is not None else None
        main_title, main_text = self._build_main_panel()
        return TuiViewModel(
            mission_id=self.mission_id,
            phase=mission.phase.value,
            status=mission.status.value,
            current_gate=current_gate,
            sidebar_text=self._build_sidebar_text(),
            main_title=main_title,
            main_text=main_text,
            actions_text=self._build_actions_text(),
        )

    def run_command(self, command: str) -> TuiCommandResult:
        normalized = command.strip()
        if not normalized:
            return TuiCommandResult(command="", output="请输入命令", view=self.build_view())
        try:
            output, exit_requested = self._dispatch(normalized)
            return TuiCommandResult(
                command=normalized,
                output=output,
                view=self.build_view(),
                exit_requested=exit_requested,
            )
        except (MissionArtifactError, MissionControlError) as exc:
            return TuiCommandResult(
                command=normalized,
                output=f"error: {exc}",
                view=self.build_view(),
            )

    def _dispatch(self, command: str) -> tuple[str, bool]:
        parts = shlex.split(command)
        verb = parts[0].lstrip(":").lower()
        args = parts[1:]
        if verb in {"quit", "exit"}:
            return "session closed", True
        if verb == "help":
            return self._build_help_text(), False
        if verb == "missions":
            self.watch_mode = False
            self.focused_inspect_args = None
            return self._list_missions(), False
        if verb == "switch":
            target_mission_id = self._required_arg(args, 0, "switch requires <mission_id>")
            self._service.get_mission(target_mission_id)
            self.mission_id = target_mission_id
            self.focused_inspect_args = None
            self.watch_mode = False
            return self._build_status_text(), False
        if verb in {"back", "reset"}:
            self.focused_inspect_args = None
            self.watch_mode = False
            return "main panel reset to default focus", False
        if verb == "status":
            self.watch_mode = False
            self.focused_inspect_args = None
            return self._build_status_text(), False
        if verb == "watch":
            self.watch_mode = True
            self.focused_inspect_args = None
            return "timeline watch mode enabled", False
        if verb == "open-workspace":
            task_id = self._required_arg(args, 0, "open-workspace requires <task_id>")
            payload = self._service.get_task_workspace(self.mission_id, task_id)
            return str(payload["workspace_path"]), False
        if verb == "inspect":
            return self._inspect(args), False
        if verb == "approve":
            return self._handle_gate_action(GateAction.APPROVE, args), False
        if verb == "reject":
            return self._handle_gate_action(GateAction.REJECT, args), False
        if verb == "revise":
            return self._handle_gate_action(GateAction.REVISE, args), False
        if verb == "approve-all":
            return self._handle_proposal_bulk_action(GateAction.APPROVE), False
        if verb == "reject-all":
            return self._handle_proposal_bulk_action(GateAction.REJECT), False
        raise MissionControlError(f"unsupported command {verb!r}")

    def _build_help_text(self) -> str:
        commands = [
            "status",
            "inspect <artifact>",
            "missions",
            "switch <mission_id>",
            "approve",
            "revise <comments>",
            "reject <comments>",
            "approve-all",
            "reject-all",
            "watch",
            "back",
        ]
        if self._workspace_command_visible():
            commands.append("open-workspace <task_id>")
        commands.extend(["help", "quit"])
        return "commands: " + ", ".join(commands)

    def _build_status_text(self) -> str:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        lines = [
            f"project_root: {self.runtime.project_root}",
            f"state_root: {self.runtime.state_root}",
            f"mission_id: {self.mission_id}",
            f"phase: {mission.phase.value}",
            f"status: {mission.status.value}",
            "current_gate: "
            + (mission.current_gate.value if mission.current_gate is not None else "None"),
            "planning_modules: " + ",".join(record.planning_modules),
            f"accepted: {record.acceptance_summary.accepted}",
        ]
        if mission.current_gate is not None:
            packet = self._service.get_gate_packet(self.mission_id, mission.current_gate)
            lines.append(f"gate_summary: {packet.summary}")
            lines.append(
                "allowed_actions: "
                + ",".join(action.value for action in packet.allowed_actions)
            )
        workspace_entries = self._service.list_task_workspaces(self.mission_id)
        if workspace_entries:
            lines.append(
                "workspace_tasks: "
                + ",".join(self._format_workspace_status(entry) for entry in workspace_entries)
            )
        operations_summary = self._service.get_operations_summary(self.mission_id)
        lines.append(
            "operations: "
            f"total={operations_summary.total_count}, "
            f"traces={operations_summary.trace_count}, "
            f"succeeded={operations_summary.succeeded_count}, "
            f"failed={operations_summary.failed_count}, "
            f"blocked={operations_summary.blocked_count}"
        )
        return "\n".join(lines)

    def _build_timeline_text(self, *, limit: int = 20) -> str:
        events = self._service.get_timeline(self.mission_id)
        if not events:
            return "timeline is empty"
        lines = []
        for event in events[-limit:]:
            payload = json.dumps(
                self._to_payload(event.payload),
                ensure_ascii=False,
                sort_keys=True,
            )
            lines.append(f"{event.event_id:04d} {event.event_type} {payload}")
        return "\n".join(lines)

    def _build_sidebar_text(self) -> str:
        return "\n".join(
            [
                "Status",
                self._build_status_text(),
                "",
                "Recent Timeline",
                self._build_timeline_text(limit=10),
            ]
        )

    def _build_main_panel(self) -> tuple[str, str]:
        if self.watch_mode:
            return "Timeline Watch", self._build_timeline_text(limit=40)
        inspect_args = self.focused_inspect_args or self._default_inspect_args()
        title, payload = self._resolve_inspect_payload(list(inspect_args))
        return title, self._serialize(payload)

    def _default_inspect_args(self) -> tuple[str, ...]:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        if mission.current_gate is not None:
            return ("gate_packet",)
        if mission.phase.value in {"executing", "gate_b_pending"}:
            return ("task_tree",)
        if mission.phase.value in {"governing", "completed"}:
            return ("proposals",)
        return ("brief",)

    def _build_actions_text(self) -> str:
        record = self._service.get_mission(self.mission_id)
        actions = [
            "status",
            "inspect brief",
            "inspect gate_packet",
            "inspect operations-traces",
            "missions",
            "watch",
            "back",
        ]
        current_gate = record.mission_snapshot.current_gate
        if current_gate is not None:
            if current_gate == GateName.GATE_C:
                actions.extend(["approve", "reject", "approve-all", "reject-all"])
            else:
                packet = self._service.get_gate_packet(self.mission_id, current_gate)
                actions.extend(action.value for action in packet.allowed_actions)
        if self._workspace_command_visible():
            actions.append("open-workspace <task_id>")
        actions.extend(["switch <mission_id>", "help", "quit"])
        return "\n".join(dict.fromkeys(actions))

    def _inspect(self, args: list[str]) -> str:
        if not args:
            raise MissionControlError("inspect requires an artifact selector")
        self.watch_mode = False
        self.focused_inspect_args = tuple(args)
        _title, payload = self._resolve_inspect_payload(args)
        return self._serialize(payload)

    def _resolve_inspect_payload(self, args: list[str]) -> tuple[str, Any]:
        selector = args[0].lower()
        payload: Any
        if selector == "brief":
            title = "Mission Brief"
            payload = self._service.get_brief(self.mission_id)
        elif selector in {"memo", "option-memo", "option_memo"}:
            title = "Option Memo"
            payload = self._service.get_option_memo(self.mission_id)
        elif selector == "cards":
            title = "Viewpoint Cards"
            payload = self._service.get_cards(self.mission_id)
        elif selector in {"gate", "gate-packet", "gate_packet"}:
            record = self._service.get_mission(self.mission_id)
            if record.mission_snapshot.current_gate is None:
                raise MissionControlError("mission is not waiting on a gate")
            title = "Gate Packet"
            payload = self._service.get_gate_packet(
                self.mission_id,
                record.mission_snapshot.current_gate,
            )
        elif selector == "task_tree":
            title = "Task Tree"
            payload = self._service.get_task_tree(self.mission_id)
        elif selector in {"reports", "execution_reports"}:
            title = "Execution Reports"
            payload = self._service.get_execution_reports(self.mission_id)
        elif selector == "report":
            task_id = self._required_arg(args, 1, "report requires <task_id>")
            title = f"Execution Report {task_id}"
            payload = self._find_payload_by_key(
                self._service.get_execution_reports(self.mission_id),
                key="task_id",
                value=task_id,
            )
        elif selector in {"qa", "qa_reports"} and len(args) == 1:
            title = "QA Reports"
            payload = self._service.get_qa_reports(self.mission_id)
        elif selector == "qa":
            task_id = self._required_arg(args, 1, "qa requires <task_id>")
            title = f"QA Report {task_id}"
            payload = self._find_payload_by_key(
                self._service.get_qa_reports(self.mission_id),
                key="task_id",
                value=task_id,
            )
        elif selector in {"repository_qa", "repository-qa", "repository_qa_report"}:
            title = "Repository QA"
            payload = self._service.get_repository_qa_report(self.mission_id)
        elif selector in {"workspaces", "workspace-list", "workspace_list"}:
            title = "Workspaces"
            payload = self._service.list_task_workspaces(self.mission_id)
        elif selector in {"proposals", "proposal"} and len(args) == 1:
            title = "Proposals"
            payload = self._service.get_proposals(self.mission_id)
        elif selector == "proposal":
            proposal_id = self._required_arg(args, 1, "proposal requires <proposal_id>")
            title = f"Proposal {proposal_id}"
            payload = self._find_payload_by_key(
                self._service.get_proposals(self.mission_id),
                key="proposal_id",
                value=proposal_id,
            )
        elif selector == "governance":
            title = "Governance"
            payload = self._service.get_governance(self.mission_id)
        elif selector == "timeline":
            title = "Timeline"
            payload = self._service.get_timeline(self.mission_id)
        elif selector == "operations":
            title = "Operations"
            payload = self._service.get_operations(self.mission_id)
        elif selector in {"operations_summary", "operations-summary"}:
            title = "Operations Summary"
            payload = self._service.get_operations_summary(self.mission_id)
        elif selector in {"operations_traces", "operations-traces"}:
            title = "Operation Traces"
            payload = self._service.get_operation_traces(self.mission_id)
        elif selector in {"operations_trace", "operation-trace", "operation_trace"}:
            trace_id = self._required_arg(args, 1, "operations_trace requires <trace_id>")
            title = f"Trace Tree {trace_id}"
            payload = self._service.get_operation_trace_tree(self.mission_id, trace_id)
        elif selector == "patch":
            task_id = self._required_arg(args, 1, "patch requires <task_id>")
            title = f"Patch {task_id}"
            payload = self._service.get_patch(self.mission_id, task_id)
        else:
            raise MissionControlError(f"unsupported inspect selector {selector!r}")
        return title, payload

    def _handle_gate_action(self, action: GateAction, args: list[str]) -> str:
        record = self._service.get_mission(self.mission_id)
        current_gate = record.mission_snapshot.current_gate
        if current_gate is None:
            raise MissionControlError("mission is not waiting on a gate")
        if current_gate == GateName.GATE_C:
            return self._handle_gate_c_action(action, args)
        comments = " ".join(args).strip() or None
        updated = self._service.decide_gate(
            self.mission_id,
            GateDecision(
                gate=current_gate,
                action=action,
                comments=comments,
            ),
        )
        self.mission_id = updated.mission_snapshot.mission_id
        self.focused_inspect_args = None
        self.watch_mode = False
        return self._build_status_text()

    def _handle_gate_c_action(self, action: GateAction, args: list[str]) -> str:
        if action == GateAction.REVISE:
            raise MissionControlError(
                "Gate C does not support revise; use approve/reject proposal decisions"
            )
        pending = [
            proposal
            for proposal in self._service.get_proposals(self.mission_id)
            if proposal.status.value == "pending"
        ]
        if not pending:
            raise MissionControlError("mission has no pending proposals")
        proposal_id: str | None = None
        comments: str | None = None
        if args:
            if len(args) == 1 and len(pending) == 1 and args[0] != pending[0].proposal_id:
                comments = args[0]
            else:
                proposal_id = args[0]
                comments = " ".join(args[1:]).strip() or None
        if proposal_id is None:
            if len(pending) != 1:
                raise MissionControlError(
                    "multiple pending proposals; use approve <proposal_id> / "
                    "reject <proposal_id> or approve-all / reject-all"
                )
            proposal_id = pending[0].proposal_id
        updated = self._service.decide_proposal(
            self.mission_id,
            proposal_id,
            action=action,
            comments=comments,
        )
        self.mission_id = updated.mission_snapshot.mission_id
        self.focused_inspect_args = None
        self.watch_mode = False
        return self._build_status_text()

    def _handle_proposal_bulk_action(self, action: GateAction) -> str:
        proposals = [
            proposal
            for proposal in self._service.get_proposals(self.mission_id)
            if proposal.status.value == "pending"
        ]
        if not proposals:
            raise MissionControlError("mission has no pending proposals")
        for proposal in proposals:
            updated = self._service.decide_proposal(
                self.mission_id,
                proposal.proposal_id,
                action=action,
            )
            self.mission_id = updated.mission_snapshot.mission_id
        self.focused_inspect_args = None
        self.watch_mode = False
        return self._build_status_text()

    def _workspace_command_visible(self) -> bool:
        return any(
            self._workspace_entry_is_openable(entry)
            for entry in self._service.list_task_workspaces(self.mission_id)
        )

    @staticmethod
    def _workspace_entry_is_openable(entry: dict[str, object]) -> bool:
        metadata = entry.get("metadata")
        if not isinstance(metadata, dict):
            return True
        return metadata.get("workspace_exists") is not False

    @staticmethod
    def _format_workspace_status(entry: dict[str, object]) -> str:
        task_id = str(entry["task_id"])
        metadata = entry.get("metadata")
        if not isinstance(metadata, dict):
            return f"{task_id}(active)"
        lifecycle_status = metadata.get("lifecycle_status")
        recovery_action = metadata.get("recovery_action")
        if isinstance(lifecycle_status, str) and lifecycle_status:
            if isinstance(recovery_action, str) and recovery_action:
                return f"{task_id}({lifecycle_status}:{recovery_action})"
            return f"{task_id}({lifecycle_status})"
        if metadata.get("workspace_exists") is False:
            return f"{task_id}(finalized)"
        return f"{task_id}(active)"

    def _list_missions(self) -> str:
        missions = self._service.list_missions()
        payload = [self._to_payload(item) for item in missions]
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _find_payload_by_key(self, values: Any, *, key: str, value: str) -> Any:
        for item in self._to_payload(values):
            if item.get(key) == value:
                return item
        raise MissionArtifactError(f"{key}={value!r} not found")

    @staticmethod
    def _required_arg(args: list[str], index: int, message: str) -> str:
        if len(args) <= index:
            raise MissionControlError(message)
        return args[index]

    def _serialize(self, value: Any) -> str:
        return json.dumps(self._to_payload(value), ensure_ascii=False, indent=2)

    @staticmethod
    def _to_payload(value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if isinstance(value, tuple):
            return [CodeMeshTuiPresenter._to_payload(item) for item in value]
        if isinstance(value, list):
            return [CodeMeshTuiPresenter._to_payload(item) for item in value]
        if isinstance(value, dict):
            return {
                key: CodeMeshTuiPresenter._to_payload(item)
                for key, item in value.items()
            }
        return value


__all__ = ["CodeMeshTuiPresenter", "TuiCommandResult", "TuiViewModel"]
