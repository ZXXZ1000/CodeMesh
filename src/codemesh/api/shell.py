from __future__ import annotations

import difflib
import json
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TextIO, cast

from codemesh.api.schemas import WORKSPACE_RECOVERY_ACTIONS
from codemesh.api.services import (
    MissionApiService,
    MissionServiceUnavailableError,
    invoke_task_intervention,
    invoke_workspace_recovery,
)
from codemesh.app import CodeMeshRuntime
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import (
    MissionArtifactError,
    MissionControlError,
    MissionControlService,
    MissionEvent,
)

PromptInput = Callable[[str], str]
INSPECT_SELECTORS = (
    "brief",
    "memo",
    "option-memo",
    "cards",
    "gate_packet",
    "task_tree",
    "reports",
    "report <task_id>",
    "qa",
    "qa <task_id>",
    "repository-qa",
    "task-interventions",
    "runtime-health",
    "runtime-layout",
    "workspaces",
    "proposals",
    "proposal <proposal_id>",
    "governance",
    "timeline",
    "operations",
    "operations-summary",
    "operations-diagnosis",
    "operations-traces",
    "operation-trace <trace_id>",
    "patch <task_id>",
)
TIMELINE_DEFAULT_LIMIT = 40
TIMELINE_MAX_LIMIT = 500
TIMELINE_PAYLOAD_PREVIEW_CHARS = 240
WATCH_MODES = ("all", "failures")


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
            except (
                MissionArtifactError,
                MissionControlError,
                MissionServiceUnavailableError,
            ) as exc:
                self.out.write(f"error: {exc}\n")
                self.out.write(
                    "hint: run 'next' for guided actions or 'help' for full commands\n"
                )

    def _build_prompt(self) -> str:
        return f"codemesh:{self.mission_id}> "

    def _dispatch(self, command: str) -> bool:
        parts = shlex.split(command)
        verb = parts[0].lstrip(":").lower()
        args = parts[1:]
        if verb in {"quit", "exit"}:
            return True
        if verb in {"help", "?"}:
            self._write_help()
            return False
        if verb == "next":
            self._write_next()
            return False
        if verb == "status":
            self._write_status()
            return False
        if verb == "watch":
            self._write_timeline(args)
            return False
        if verb == "open-workspace":
            self._write_workspace(args)
            return False
        if verb == "recover-workspace":
            self._recover_workspace(args)
            return False
        if verb == "intervene":
            self._intervene_task(args)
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
        raise self._unsupported_command_error(verb)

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
        quick_start = self._next_actions()
        commands = [
            "status",
            "next",
            "inspect <artifact>",
            "inspect targets",
            "approve",
            "revise <comments>",
            "reject <comments>",
            "approve-all",
            "reject-all",
            "watch [limit|mode] [limit|mode]",
        ]
        if self._workspace_command_visible():
            commands.append("open-workspace <task_id>")
        if self._workspace_recovery_command_visible():
            commands.append(
                "recover-workspace <task_id> <retry|cleanup> [comments...]"
            )
        commands.append(
            "intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...]"
        )
        commands.extend(["help", "quit"])
        if quick_start:
            self.out.write("next_actions: " + ", ".join(quick_start) + "\n")
        self.out.write("commands: " + ", ".join(commands) + "\n")

    def _write_next(self) -> None:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        current_gate = mission.current_gate.value if mission.current_gate is not None else "none"
        self.out.write(f"next_phase: {mission.phase.value}\n")
        self.out.write(f"next_gate: {current_gate}\n")
        for index, (command, reason) in enumerate(self._next_action_items(), start=1):
            self.out.write(f"{index}. {command} - {reason}\n")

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
            recovery_entries = self._workspace_recovery_entries(workspace_entries)
            if recovery_entries:
                self.out.write(
                    "workspace_recovery: "
                    + ",".join(recovery_entries)
                    + "\n"
                )
        operations_summary = self._service.get_operations_summary(self.mission_id)
        self.out.write(
            "operations: "
            f"total={self._operation_summary_count(operations_summary, 'total_count')},"
            f"traces={self._operation_summary_count(operations_summary, 'trace_count')},"
            f"succeeded={self._operation_summary_count(operations_summary, 'succeeded_count')},"
            f"failed={self._operation_summary_count(operations_summary, 'failed_count')},"
            f"blocked={self._operation_summary_count(operations_summary, 'blocked_count')}\n"
        )
        next_actions = self._next_actions()
        if next_actions:
            self.out.write("next_actions: " + ",".join(next_actions) + "\n")

    def _write_timeline(self, args: list[str]) -> None:
        mode, limit = self._parse_watch_args(args)
        events = list(self._service.get_timeline(self.mission_id))
        if mode != "all":
            events = [
                event
                for event in events
                if self._timeline_matches_watch_mode(event, mode=mode)
            ]
        if limit > 0:
            events = events[-limit:]
        self.out.write(f"timeline(mode={mode},last={len(events)})\n")
        for event in events:
            payload = self._to_payload(event.payload)
            serialized_payload = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            serialized_payload = self._truncate_text(
                serialized_payload,
                limit=TIMELINE_PAYLOAD_PREVIEW_CHARS,
            )
            self.out.write(f"{event.event_id:04d} {event.event_type} {serialized_payload}\n")

    def _write_workspace(self, args: list[str]) -> None:
        task_id = self._required_arg(args, 0, "open-workspace requires <task_id>")
        payload = self._service.get_task_workspace(self.mission_id, task_id)
        self.out.write(f"{payload['workspace_path']}\n")

    def _recover_workspace(self, args: list[str]) -> None:
        task_id = self._required_arg(
            args,
            0,
            "recover-workspace requires <task_id> <retry|cleanup> [comments...]",
        )
        action = self._required_arg(
            args,
            1,
            "recover-workspace requires <task_id> <retry|cleanup> [comments...]",
        ).lower()
        if action not in WORKSPACE_RECOVERY_ACTIONS:
            allowed = "|".join(WORKSPACE_RECOVERY_ACTIONS)
            raise MissionControlError(
                f"recover-workspace action must be one of: {allowed}"
            )
        comments = " ".join(args[2:]).strip() or None
        payload = invoke_workspace_recovery(
            cast(MissionApiService, self._service),
            self.mission_id,
            task_id,
            action=action,
            comments=comments,
        )
        self.out.write(json.dumps(self._to_payload(payload), ensure_ascii=False, indent=2))
        self.out.write("\n")

    def _intervene_task(self, args: list[str]) -> None:
        task_id = self._required_arg(
            args,
            0,
            (
                "intervene requires <task_id> "
                "<manual_fix|retry_with_guidance|skip|abort_branch> [payload...]"
            ),
        )
        action = self._required_arg(
            args,
            1,
            (
                "intervene requires <task_id> "
                "<manual_fix|retry_with_guidance|skip|abort_branch> [payload...]"
            ),
        ).lower()
        allowed_actions = {"manual_fix", "retry_with_guidance", "skip", "abort_branch"}
        if action not in allowed_actions:
            allowed = "|".join(sorted(allowed_actions))
            raise MissionControlError(
                f"intervene action must be one of: {allowed}"
            )
        payload_text = " ".join(args[2:]).strip() or None
        intervention_payload = invoke_task_intervention(
            cast(MissionApiService, self._service),
            self.mission_id,
            task_id,
            action=action,
            guidance=payload_text if action != "manual_fix" else None,
            patch_content=payload_text if action == "manual_fix" else None,
            project_root=self.runtime.project_root,
        )
        self.out.write(
            json.dumps(self._to_payload(intervention_payload), ensure_ascii=False, indent=2)
        )
        self.out.write("\n")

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
        elif selector in {
            "task_interventions",
            "task-interventions",
            "interventions",
        }:
            payload = self._service.get_task_interventions(self.mission_id)
        elif selector in {"runtime-health", "runtime_health"}:
            payload = self._service.get_runtime_health(self.mission_id)
        elif selector in {"runtime-layout", "runtime_layout"}:
            payload = self._service.get_runtime_layout(self.mission_id)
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
        elif selector in {"operations_diagnosis", "operations-diagnosis"}:
            payload = self._read_operations_diagnosis()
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
        elif selector in {"targets", "help"}:
            payload = {"selectors": INSPECT_SELECTORS}
        else:
            raise self._unsupported_inspect_selector_error(selector)
        self.out.write(json.dumps(self._to_payload(payload), ensure_ascii=False, indent=2))
        self.out.write("\n")

    def _next_actions(self) -> tuple[str, ...]:
        return tuple(
            command
            for command, _reason in self._next_action_items()
        )

    def _next_action_items(self) -> tuple[tuple[str, str], ...]:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        actions: list[tuple[str, str]] = []
        if mission.current_gate is not None:
            if mission.current_gate == GateName.GATE_C:
                pending = [
                    proposal
                    for proposal in self._service.get_proposals(self.mission_id)
                    if proposal.status.value == "pending"
                ]
                if len(pending) <= 1:
                    actions.extend(
                        [
                            ("approve", "批准当前提案并继续治理流程"),
                            ("reject", "拒绝当前提案并保留治理阶段"),
                        ]
                    )
                else:
                    actions.extend(
                        [
                            ("approve <proposal_id>", "按提案逐条批准，保留选择性"),
                            ("reject <proposal_id>", "按提案逐条拒绝，保留其他提案"),
                            ("approve-all", "一次批准全部 pending 提案"),
                            ("reject-all", "一次拒绝全部 pending 提案"),
                        ]
                    )
                actions.append(("inspect proposals", "先查看提案差异，再做 Gate C 决策"))
            else:
                packet = self._service.get_gate_packet(self.mission_id, mission.current_gate)
                for action in packet.allowed_actions:
                    if action.value == "approve":
                        reason = "当前 gate 信息已充分，进入下一阶段"
                    elif action.value == "revise":
                        reason = "补充意见并触发增量重跑，不覆盖旧历史"
                    elif action.value == "reject":
                        reason = "当前方向不可接受，结束该路径"
                    else:
                        reason = "执行当前 gate 的允许动作"
                    actions.append((action.value, reason))
                actions.append(("inspect gate_packet", "先看审批包证据，再做 Gate 决策"))
        elif mission.phase.value in {"executing", "gate_b_pending"}:
            actions.extend(
                [
                    ("inspect task_tree", "查看任务树进度、依赖和分支状态"),
                    ("inspect operations-diagnosis", "先定位最新失败面，再下钻 trace 或 QA"),
                ]
            )
        elif mission.phase.value in {"governing", "completed"}:
            actions.append(("inspect proposals", "复核治理提案与最终治理结论"))
        else:
            actions.append(("inspect brief", "确认目标、边界和验收标准"))
        if self._workspace_recovery_command_visible():
            actions.append(
                (
                    "recover-workspace <task_id> <retry|cleanup>",
                    "对 merge_blocked/retained 现场执行可恢复动作",
                )
            )
        actions.extend(
            [
                ("watch [limit|mode] [limit|mode]", "观察 timeline，或只看 failures"),
                ("help", "查看当前可用命令与参数格式"),
            ]
        )
        deduplicated: list[tuple[str, str]] = []
        seen_commands: set[str] = set()
        for command, reason in actions:
            if command in seen_commands:
                continue
            deduplicated.append((command, reason))
            seen_commands.add(command)
        return tuple(deduplicated)

    def _available_commands(self) -> tuple[str, ...]:
        commands = [
            "status",
            "next",
            "inspect",
            "approve",
            "revise",
            "reject",
            "approve-all",
            "reject-all",
            "watch",
            "intervene",
            "help",
            "quit",
        ]
        if self._workspace_command_visible():
            commands.append("open-workspace")
        if self._workspace_recovery_command_visible():
            commands.append("recover-workspace")
        return tuple(dict.fromkeys(commands))

    @staticmethod
    def _timeline_matches_watch_mode(
        event: MissionEvent,
        *,
        mode: str,
    ) -> bool:
        if mode == "all":
            return True
        if mode != "failures":
            return True
        event_type = event.event_type.lower()
        if any(
            token in event_type
            for token in ("fail", "blocked", "error", "reject", "abort")
        ):
            return True
        payload = InteractiveMissionShell._to_payload(event.payload)
        if isinstance(payload, dict):
            for key in ("status", "result", "severity"):
                value = payload.get(key)
                if isinstance(value, str) and any(
                    token in value.lower()
                    for token in ("fail", "blocked", "error", "critical", "reject", "abort")
                ):
                    return True
        return False

    def _unsupported_command_error(self, verb: str) -> MissionControlError:
        suggestion = self._closest_match(verb, self._available_commands())
        if suggestion is None:
            return MissionControlError(
                f"unsupported command {verb!r}; type 'help' for commands"
            )
        return MissionControlError(
            f"unsupported command {verb!r}; did you mean {suggestion!r}? type 'help' for commands"
        )

    def _unsupported_inspect_selector_error(self, selector: str) -> MissionControlError:
        selector_candidates = tuple(
            entry.split(" ", 1)[0]
            for entry in INSPECT_SELECTORS
        )
        suggestion = self._closest_match(selector, selector_candidates)
        if suggestion is None:
            return MissionControlError(
                f"unsupported inspect selector {selector!r}; "
                "run 'inspect targets' for supported selectors"
            )
        return MissionControlError(
            f"unsupported inspect selector {selector!r}; did you mean {suggestion!r}? "
            "run 'inspect targets' for supported selectors"
        )

    @staticmethod
    def _closest_match(needle: str, candidates: tuple[str, ...]) -> str | None:
        matches = difflib.get_close_matches(needle, candidates, n=1, cutoff=0.55)
        if not matches:
            return None
        return matches[0]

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

    def _workspace_recovery_command_visible(self) -> bool:
        return bool(
            self._workspace_recovery_entries(
                self._service.list_task_workspaces(self.mission_id)
            )
        )

    @classmethod
    def _workspace_recovery_entries(
        cls,
        entries: list[dict[str, object]] | tuple[dict[str, object], ...],
    ) -> list[str]:
        recovery_entries: list[str] = []
        for entry in entries:
            actions = cls._workspace_entry_recovery_actions(entry)
            if not actions:
                continue
            recovery_entries.append(f"{entry['task_id']}[{','.join(actions)}]")
        return recovery_entries

    @staticmethod
    def _workspace_entry_recovery_actions(entry: dict[str, object]) -> tuple[str, ...]:
        metadata = InteractiveMissionShell._entry_metadata(entry)
        actions: list[str] = []
        retry_safe = entry.get("retry_safe")
        if retry_safe is None:
            retry_safe = metadata.get("retry_safe")
        cleanup_safe = entry.get("cleanup_safe")
        if cleanup_safe is None:
            cleanup_safe = metadata.get("cleanup_safe")
        recovery_action = entry.get("recovery_action")
        if not isinstance(recovery_action, str):
            recovery_action = metadata.get("recovery_action")
        if retry_safe is True or recovery_action == "retry":
            actions.append("retry")
        if cleanup_safe is True or recovery_action == "cleanup":
            actions.append("cleanup")
        return tuple(actions)

    @staticmethod
    def _workspace_entry_is_openable(entry: dict[str, object]) -> bool:
        metadata = InteractiveMissionShell._entry_metadata(entry)
        openable = entry.get("openable")
        if openable is None:
            openable = metadata.get("openable")
        if isinstance(openable, bool):
            return openable
        workspace_exists = entry.get("workspace_exists")
        if workspace_exists is None:
            workspace_exists = metadata.get("workspace_exists")
        if isinstance(workspace_exists, bool):
            return workspace_exists
        lifecycle_status = entry.get("lifecycle_status")
        if lifecycle_status is None:
            lifecycle_status = metadata.get("lifecycle_status")
        return lifecycle_status != "cleaned"

    @staticmethod
    def _format_workspace_status(entry: dict[str, object]) -> str:
        task_id = str(entry["task_id"])
        metadata = InteractiveMissionShell._entry_metadata(entry)
        lifecycle_status = entry.get("lifecycle_status")
        if lifecycle_status is None:
            lifecycle_status = metadata.get("lifecycle_status")
        if isinstance(lifecycle_status, str) and lifecycle_status:
            return f"{task_id}({lifecycle_status})"
        workspace_exists = entry.get("workspace_exists")
        if workspace_exists is None:
            workspace_exists = metadata.get("workspace_exists")
        if workspace_exists is False:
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
    def _truncate_text(value: str, *, limit: int) -> str:
        if len(value) <= limit:
            return value
        return value[: limit - 3] + "..."

    def _parse_watch_args(self, args: list[str]) -> tuple[str, int]:
        if len(args) > 2:
            raise MissionControlError(
                "watch accepts up to two optional arguments: [limit|mode] [limit|mode]"
            )
        mode = "all"
        limit = TIMELINE_DEFAULT_LIMIT
        for raw in args:
            token = raw.strip().lower()
            if token.isdigit():
                parsed_limit = int(token)
                if parsed_limit <= 0:
                    raise MissionControlError("watch limit must be a positive integer")
                limit = min(parsed_limit, TIMELINE_MAX_LIMIT)
                continue
            if token in WATCH_MODES:
                mode = token
                continue
            modes = "|".join(WATCH_MODES)
            raise MissionControlError(
                f"watch mode must be one of: {modes} (or provide a positive integer limit)"
            )
        return mode, limit

    @staticmethod
    def _entry_metadata(entry: dict[str, object]) -> dict[str, object]:
        metadata = entry.get("metadata")
        if isinstance(metadata, dict):
            return metadata
        return {}

    @staticmethod
    def _operation_summary_count(summary: object, key: str) -> int:
        if isinstance(summary, dict):
            value = summary.get(key)
        else:
            value = getattr(summary, key, None)
        if isinstance(value, int):
            return value
        return 0

    @staticmethod
    def _extract_operations_diagnosis(summary_payload: Any) -> dict[str, Any]:
        if isinstance(summary_payload, dict):
            diagnosis = summary_payload.get("diagnosis")
            if isinstance(diagnosis, dict):
                return diagnosis
            mission_id = summary_payload.get("mission_id")
            mission_value = mission_id if isinstance(mission_id, str) else "unknown"
            return {
                "mission_id": mission_value,
                "severity": "info",
                "recommended_surface": "timeline",
                "reason": "operations summary does not expose diagnosis metadata",
                "latest_failure_event": None,
                "latest_trace_id": None,
                "latest_task_id": None,
                "primary_inspect_selector": "operations-summary",
                "suggested_inspect_selectors": (
                    "operations-summary",
                    "operations-traces",
                    "timeline",
                ),
                "suggested_queries": (
                    "inspect operations_summary",
                    "inspect operations_traces",
                    "inspect timeline",
                ),
            }
        return {
            "mission_id": "unknown",
            "severity": "info",
            "recommended_surface": "timeline",
            "reason": "operations summary payload is not a structured object",
            "latest_failure_event": None,
            "latest_trace_id": None,
            "latest_task_id": None,
            "primary_inspect_selector": "operations-summary",
            "suggested_inspect_selectors": (
                "operations-summary",
                "operations-traces",
                "timeline",
            ),
            "suggested_queries": (
                "inspect operations_summary",
                "inspect operations_traces",
                "inspect timeline",
            ),
        }

    def _read_operations_diagnosis(self) -> dict[str, Any]:
        diagnosis_reader = getattr(self._service, "get_operations_diagnosis", None)
        if callable(diagnosis_reader):
            diagnosis_payload = self._to_payload(diagnosis_reader(self.mission_id))
            if isinstance(diagnosis_payload, dict):
                return diagnosis_payload
        return self._extract_operations_diagnosis(
            self._to_payload(self._service.get_operations_summary(self.mission_id))
        )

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
