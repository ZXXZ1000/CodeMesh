from __future__ import annotations

import json
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TextIO

from codemesh.app import CodeMeshRuntime
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionArtifactError, MissionControlError, MissionControlService

PromptInput = Callable[[str], str]


@dataclass(slots=True)
class InteractiveMissionShell:
    runtime: CodeMeshRuntime
    mission_id: str
    out: TextIO
    prompt_input: PromptInput = input

    def run(self) -> int:
        self._write_banner()
        self._write_status()
        while True:
            try:
                raw_command = self.prompt_input(self._build_prompt())
            except EOFError:
                self.out.write("session closed\n")
                return 0
            command = raw_command.strip()
            if not command:
                continue
            try:
                if self._dispatch(command):
                    self.out.write("session closed\n")
                    return 0
            except (MissionArtifactError, MissionControlError) as exc:
                self.out.write(f"error: {exc}\n")

    def _build_prompt(self) -> str:
        return f"codemesh:{self.mission_id}> "

    def _dispatch(self, command: str) -> bool:
        parts = shlex.split(command)
        verb = parts[0].lstrip(":").lower()
        args = parts[1:]
        if verb in {"quit", "exit"}:
            return True
        if verb == "help":
            self._write_help()
            return False
        if verb == "status":
            self._write_status()
            return False
        if verb == "watch":
            self._write_timeline()
            return False
        if verb == "open-workspace":
            self._write_workspace(args)
            return False
        if verb == "inspect":
            self._write_inspect(args)
            return False
        if verb == "approve":
            self._handle_gate_action(GateAction.APPROVE, args)
            return False
        if verb == "reject":
            self._handle_gate_action(GateAction.REJECT, args)
            return False
        if verb == "revise":
            self._handle_gate_action(GateAction.REVISE, args)
            return False
        if verb == "approve-all":
            self._handle_proposal_bulk_action(GateAction.APPROVE)
            return False
        if verb == "reject-all":
            self._handle_proposal_bulk_action(GateAction.REJECT)
            return False
        raise MissionControlError(f"unsupported command {verb!r}")

    @property
    def _service(self) -> MissionControlService:
        return self.runtime.mission_control_service

    def _write_banner(self) -> None:
        self.out.write("CodeMesh interactive shell\n")
        self.out.write(f"project_root: {self.runtime.project_root}\n")
        self.out.write(f"state_root: {self.runtime.state_root}\n")
        self.out.write(f"mission_id: {self.mission_id}\n")
        self.out.write("type 'help' for commands\n")

    def _write_help(self) -> None:
        commands = [
            "status",
            "inspect <artifact>",
            "approve",
            "revise <comments>",
            "reject <comments>",
            "approve-all",
            "reject-all",
            "watch",
        ]
        if self._workspace_command_visible():
            commands.append("open-workspace <task_id>")
        commands.extend(["help", "quit"])
        self.out.write("commands: " + ", ".join(commands) + "\n")

    def _write_status(self) -> None:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        self.out.write(f"phase: {mission.phase.value}\n")
        self.out.write(f"status: {mission.status.value}\n")
        current_gate = (
            mission.current_gate.value if mission.current_gate is not None else None
        )
        self.out.write(f"current_gate: {current_gate}\n")
        self.out.write(
            "planning_modules: "
            + ",".join(record.planning_modules)
            + "\n"
        )
        self.out.write(f"accepted: {record.acceptance_summary.accepted}\n")
        if mission.current_gate is not None:
            packet = self._service.get_gate_packet(self.mission_id, mission.current_gate)
            self.out.write(f"gate_summary: {packet.summary}\n")
            self.out.write(
                "allowed_actions: "
                + ",".join(action.value for action in packet.allowed_actions)
                + "\n"
            )
        workspace_entries = self._service.list_task_workspaces(self.mission_id)
        if workspace_entries:
            self.out.write(
                "workspace_tasks: "
                + ",".join(
                    self._format_workspace_status(entry)
                    for entry in workspace_entries
                )
                + "\n"
            )
        operations_summary = self._service.get_operations_summary(self.mission_id)
        self.out.write(
            "operations: "
            f"total={operations_summary.total_count},"
            f"traces={operations_summary.trace_count},"
            f"succeeded={operations_summary.succeeded_count},"
            f"failed={operations_summary.failed_count},"
            f"blocked={operations_summary.blocked_count}\n"
        )

    def _write_timeline(self) -> None:
        for event in self._service.get_timeline(self.mission_id):
            payload = self._to_payload(event.payload)
            serialized_payload = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            self.out.write(f"{event.event_id:04d} {event.event_type} {serialized_payload}\n")

    def _write_workspace(self, args: list[str]) -> None:
        task_id = self._required_arg(args, 0, "open-workspace requires <task_id>")
        payload = self._service.get_task_workspace(self.mission_id, task_id)
        self.out.write(f"{payload['workspace_path']}\n")

    def _write_inspect(self, args: list[str]) -> None:
        if not args:
            raise MissionControlError("inspect requires an artifact selector")
        selector = args[0].lower()
        payload: Any
        if selector == "brief":
            payload = self._service.get_brief(self.mission_id)
        elif selector in {"memo", "option-memo", "option_memo"}:
            payload = self._service.get_option_memo(self.mission_id)
        elif selector == "cards":
            payload = self._service.get_cards(self.mission_id)
        elif selector in {"gate", "gate-packet", "gate_packet"}:
            record = self._service.get_mission(self.mission_id)
            if record.mission_snapshot.current_gate is None:
                raise MissionControlError("mission is not waiting on a gate")
            payload = self._service.get_gate_packet(
                self.mission_id,
                record.mission_snapshot.current_gate,
            )
        elif selector == "task_tree":
            payload = self._service.get_task_tree(self.mission_id)
        elif selector in {"reports", "execution_reports"}:
            payload = self._service.get_execution_reports(self.mission_id)
        elif selector == "report":
            payload = self._find_payload_by_key(
                self._service.get_execution_reports(self.mission_id),
                key="task_id",
                value=self._required_arg(args, 1, "report requires <task_id>"),
            )
        elif selector in {"qa", "qa_reports"} and len(args) == 1:
            payload = self._service.get_qa_reports(self.mission_id)
        elif selector == "qa":
            payload = self._find_payload_by_key(
                self._service.get_qa_reports(self.mission_id),
                key="task_id",
                value=self._required_arg(args, 1, "qa requires <task_id>"),
            )
        elif selector in {"repository_qa", "repository-qa", "repository_qa_report"}:
            payload = self._service.get_repository_qa_report(self.mission_id)
        elif selector in {"workspaces", "workspace-list", "workspace_list"}:
            payload = self._service.list_task_workspaces(self.mission_id)
        elif selector in {"proposals", "proposal"} and len(args) == 1:
            payload = self._service.get_proposals(self.mission_id)
        elif selector == "proposal":
            payload = self._find_payload_by_key(
                self._service.get_proposals(self.mission_id),
                key="proposal_id",
                value=self._required_arg(args, 1, "proposal requires <proposal_id>"),
            )
        elif selector == "governance":
            payload = self._service.get_governance(self.mission_id)
        elif selector == "timeline":
            payload = self._service.get_timeline(self.mission_id)
        elif selector == "operations":
            payload = self._service.get_operations(self.mission_id)
        elif selector in {"operations_summary", "operations-summary"}:
            payload = self._service.get_operations_summary(self.mission_id)
        elif selector in {"operations_traces", "operations-traces"}:
            payload = self._service.get_operation_traces(self.mission_id)
        elif selector in {"operations_trace", "operation-trace", "operation_trace"}:
            payload = self._service.get_operation_trace_tree(
                self.mission_id,
                self._required_arg(
                    args,
                    1,
                    "operations_trace requires <trace_id>",
                ),
            )
        elif selector == "patch":
            payload = self._service.get_patch(
                self.mission_id,
                self._required_arg(args, 1, "patch requires <task_id>"),
            )
        else:
            raise MissionControlError(f"unsupported inspect selector {selector!r}")
        self.out.write(json.dumps(self._to_payload(payload), ensure_ascii=False, indent=2))
        self.out.write("\n")

    def _handle_gate_action(self, action: GateAction, args: list[str]) -> None:
        record = self._service.get_mission(self.mission_id)
        current_gate = record.mission_snapshot.current_gate
        if current_gate is None:
            raise MissionControlError("mission is not waiting on a gate")
        if current_gate == GateName.GATE_C:
            self._handle_gate_c_action(action, args)
            return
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
        self._write_status()

    def _handle_gate_c_action(self, action: GateAction, args: list[str]) -> None:
        if action == GateAction.REVISE:
            raise MissionControlError(
                "Gate C does not support revise; "
                "use approve/reject proposal decisions"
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
        self._write_status()

    def _handle_proposal_bulk_action(self, action: GateAction) -> None:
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
        self._write_status()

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
        if isinstance(lifecycle_status, str) and lifecycle_status:
            return f"{task_id}({lifecycle_status})"
        if metadata.get("workspace_exists") is False:
            return f"{task_id}(finalized)"
        return f"{task_id}(active)"

    def _find_payload_by_key(
        self,
        values: Any,
        *,
        key: str,
        value: str,
    ) -> Any:
        for item in self._to_payload(values):
            if item.get(key) == value:
                return item
        raise MissionArtifactError(f"{key}={value!r} not found")

    @staticmethod
    def _required_arg(args: list[str], index: int, message: str) -> str:
        if len(args) <= index:
            raise MissionControlError(message)
        return args[index]

    @staticmethod
    def _to_payload(value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if isinstance(value, tuple):
            return [InteractiveMissionShell._to_payload(item) for item in value]
        if isinstance(value, list):
            return [InteractiveMissionShell._to_payload(item) for item in value]
        if isinstance(value, dict):
            return {key: InteractiveMissionShell._to_payload(item) for key, item in value.items()}
        return value


__all__ = ["InteractiveMissionShell"]
