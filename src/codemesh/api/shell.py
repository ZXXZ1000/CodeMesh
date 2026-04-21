from __future__ import annotations

import difflib
import json
import shlex
from collections.abc import Callable, Sequence
from contextlib import redirect_stdout
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Any, TextIO, cast

from rich.console import Console
from rich.markdown import Markdown

from codemesh.api.schemas import WORKSPACE_RECOVERY_ACTIONS
from codemesh.api.services import (
    MissionApiService,
    MissionServiceUnavailableError,
    invoke_brainstorm_markdown,
    invoke_gate_markdown,
    invoke_gate_markdown_audit,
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
    MissionSchedulingError,
    build_execution_batches,
)
from codemesh.presentation import (
    render_batch_progress,
    render_branch_acceptance,
    render_repository_qa,
    render_task_tree,
)

PromptInput = Callable[[str], str]
INSPECT_SELECTORS = (
    "organization-blueprint",
    "brief",
    "goal-brief",
    "product-document",
    "architecture-document",
    "product-execution-mapping",
    "memo",
    "option-memo",
    "cards",
    "brainstorm-markdown",
    "gate_packet",
    "gate-markdown",
    "gate-markdown-audit",
    "task_tree",
    "reports",
    "report <task_id>",
    "qa",
    "qa <task_id>",
    "repository-qa",
    "module-delivery-bundles",
    "task-interventions",
    "upward-review-chain",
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
    show_entry_gate_prompt: bool = False

    def run(self) -> int:
        self._write_banner()
        self._write_status()
        self._write_entry_gate_prompt()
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

    def _write_entry_gate_prompt(self) -> None:
        if not self.show_entry_gate_prompt:
            return
        record = self._service.get_mission(self.mission_id)
        gate_name = self._gate_value(record.mission_snapshot.current_gate)
        if gate_name != GateName.GATE_A.value:
            return
        self.out.write("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n")
        self.out.write("🚪 Gate A — 请审批方向\n\n")
        report_path = self._gate_review_doc_path(GateName.GATE_A)
        if report_path is not None:
            self.out.write(f"📄 完整报告已保存: {report_path}\n\n")
        else:
            self.out.write("📄 完整报告已生成，可用 inspect gate-markdown 查看\n\n")
        self.out.write("下一步操作：\n")
        self.out.write("  approve              - 批准方向，继续执行\n")
        self.out.write('  revise "your notes"  - 提出修改意见\n')
        self.out.write("  reject               - 拒绝方向\n\n")
        self.out.write("请输入 approve / revise / reject 继续。\n")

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
        if selector in {
            "organization-blueprint",
            "organization_blueprint",
            "organization",
        }:
            payload = self._service.get_organization_blueprint()
        elif selector == "brief":
            payload = self._service.get_brief(self.mission_id)
        elif selector in {"goal-brief", "goal_brief", "goalbrief"}:
            payload = self._service.get_goal_brief(self.mission_id)
        elif selector in {"product-document", "product_document", "productdocument"}:
            payload = self._service.get_product_document(self.mission_id)
        elif selector in {
            "architecture-document",
            "architecture_document",
            "architecturedocument",
        }:
            payload = self._service.get_architecture_document(self.mission_id)
        elif selector in {
            "product-execution-mapping",
            "product_execution_mapping",
            "productexecutionmapping",
        }:
            payload = self._service.get_product_execution_mapping(self.mission_id)
        elif selector in {"memo", "option-memo", "option_memo"}:
            payload = self._service.get_option_memo(self.mission_id)
        elif selector == "cards":
            payload = self._service.get_cards(self.mission_id)
        elif selector in {
            "brainstorm",
            "brainstorm-markdown",
            "brainstorm_markdown",
            "brainstorm-md",
            "brainstorm_md",
        }:
            self._write_markdown(
                invoke_brainstorm_markdown(
                    cast(MissionApiService, self._service),
                    self.mission_id,
                )
            )
            return
        elif selector in {"gate", "gate-packet", "gate_packet"}:
            record = self._service.get_mission(self.mission_id)
            if record.mission_snapshot.current_gate is None:
                raise MissionControlError("mission is not waiting on a gate")
            payload = self._service.get_gate_packet(
                self.mission_id,
                record.mission_snapshot.current_gate,
            )
        elif selector in {
            "gate-markdown",
            "gate_markdown",
            "gate-md",
            "gate_md",
        }:
            record = self._service.get_mission(self.mission_id)
            current_gate = record.mission_snapshot.current_gate
            if current_gate is None:
                raise MissionControlError(
                    "mission is not waiting on a gate; try 'inspect brainstorm-markdown' "
                    "or run 'inspect targets' for supported selectors"
                )
            self._write_markdown(
                invoke_gate_markdown(
                    cast(MissionApiService, self._service),
                    self.mission_id,
                    current_gate,
                )
            )
            return
        elif selector in {
            "gate-markdown-audit",
            "gate_markdown_audit",
            "gate-audit-md",
            "gate_audit_md",
        }:
            record = self._service.get_mission(self.mission_id)
            current_gate = record.mission_snapshot.current_gate
            if current_gate is None:
                raise MissionControlError(
                    "mission is not waiting on a gate; try 'inspect brainstorm-markdown' "
                    "or run 'inspect targets' for supported selectors"
                )
            self._write_markdown(
                invoke_gate_markdown_audit(
                    cast(MissionApiService, self._service),
                    self.mission_id,
                    current_gate,
                )
            )
            return
        elif selector == "task_tree":
            payload = self._service.get_task_tree(self.mission_id)
            self.out.write(
                render_task_tree(
                    payload,
                    contracts=self._read_optional_payload("get_task_contracts"),
                    execution_reports=self._read_optional_payload("get_execution_reports"),
                    branch_acceptance_reports=self._read_optional_payload(
                        "get_branch_acceptance_reports"
                    ),
                    color=self._supports_color_output(),
                )
            )
            self.out.write("\n")
            return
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
            "module_delivery_bundles",
            "module-delivery-bundles",
            "module-bundles",
        }:
            payload = self._service.get_module_delivery_bundles(self.mission_id)
        elif selector in {
            "task_interventions",
            "task-interventions",
            "interventions",
        }:
            payload = self._service.get_task_interventions(self.mission_id)
        elif selector in {
            "upward_review_chain",
            "upward-review-chain",
            "review-chain",
        }:
            payload = self._service.get_upward_review_chain(self.mission_id)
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

    def _read_optional_payload(self, method_name: str) -> Any:
        reader = getattr(self._service, method_name, None)
        if not callable(reader):
            return ()
        return reader(self.mission_id)

    def _supports_color_output(self) -> bool:
        isatty = getattr(self.out, "isatty", None)
        return bool(callable(isatty) and isatty())

    def _write_markdown(self, markdown_text: str) -> None:
        if not self._supports_color_output():
            self.out.write(markdown_text)
            self.out.write("\n")
            return
        console = Console(file=self.out, force_terminal=True, color_system="truecolor")
        console.print(Markdown(markdown_text))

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
            actions.append(("inspect goal-brief", "确认目标文档、边界和验收标准"))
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

    @staticmethod
    def _gate_value(gate: object) -> str | None:
        value = getattr(gate, "value", gate)
        if isinstance(value, str):
            return value
        return None

    def _gate_review_doc_path(self, gate: GateName) -> str | None:
        state_root = self.runtime.state_root
        if state_root is None:
            return None
        artifact_refs_reader = getattr(self._service, "get_artifact_refs", None)
        if not callable(artifact_refs_reader):
            return None
        artifact_refs = self._to_payload(artifact_refs_reader(self.mission_id))
        if not isinstance(artifact_refs, dict):
            return None
        artifact_key = (
            "gate_a_markdown_id"
            if gate == GateName.GATE_A
            else "gate_b_markdown_id"
        )
        artifact_id = artifact_refs.get(artifact_key)
        if not isinstance(artifact_id, str) or not artifact_id:
            return None
        doc_path = Path(state_root) / "missions" / self.mission_id / "docs"
        doc_path = doc_path / f"{artifact_id.replace(':', '__')}.md"
        return self._display_path(doc_path)

    def _write_gate_b_completion_prompt(self) -> None:
        packet = self._to_payload(self._service.get_gate_packet(self.mission_id, GateName.GATE_B))
        if not isinstance(packet, dict):
            return
        review_package = packet.get("review_package")
        if not isinstance(review_package, dict):
            return

        self.out.write("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n")
        self.out.write("架构收敛完成\n\n")

        self._write_rendered_lines(self._render_gate_b_architecture_summary(review_package))
        self._write_rendered_lines(self._render_gate_b_checklist(review_package))
        self._write_rendered_lines(self._render_gate_b_architecture_roles(review_package))

        patch_dir = self._patch_diff_dir_path()
        if patch_dir is not None:
            self.out.write(f"📄 Patch diff: {patch_dir}\n")
        gate_b_doc = self._gate_review_doc_path(GateName.GATE_B)
        if gate_b_doc is not None:
            self.out.write(f"📄 Gate B 报告: {gate_b_doc}\n")

        self.out.write("\n")
        self.out.write("🚪 Gate B — 请审批架构\n\n")
        self.out.write("可用操作：[approve] [revise] [reject]\n\n")
        self.out.write("下一步操作：\n")
        self.out.write("  approve  - 批准架构，进入 Goal Brief 与执行规划\n")
        self.out.write("  revise   - 提出架构修改意见\n")
        self.out.write("  reject   - 拒绝架构方案\n")

    def _render_gate_b_architecture_summary(
        self,
        review_package: dict[str, Any],
    ) -> tuple[str, ...]:
        product_document = review_package.get("product_document")
        architecture_document = review_package.get("architecture_document")
        product_execution_mapping = review_package.get("product_execution_mapping")
        goal_brief_preview = review_package.get("goal_brief_preview")
        if not isinstance(product_document, dict) or not isinstance(architecture_document, dict):
            return ()

        lines = ["架构摘要："]
        product_goal = self._clean_text(product_document.get("goal"))
        if product_goal:
            lines.append(f"  Product Goal: {product_goal}")
        architecture_title = self._clean_text(architecture_document.get("title"))
        if architecture_title:
            lines.append(f"  Architecture Title: {architecture_title}")
        approved_product_modules = architecture_document.get("approved_product_modules")
        if isinstance(approved_product_modules, Sequence) and not isinstance(
            approved_product_modules,
            str | bytes | bytearray,
        ):
            modules = tuple(
                self._clean_text(entry)
                for entry in approved_product_modules
                if self._clean_text(entry)
            )
            if modules:
                lines.append(f"  Approved Product Modules: {', '.join(modules)}")
        execution_modules = architecture_document.get("recommended_modules")
        if isinstance(execution_modules, Sequence) and not isinstance(
            execution_modules,
            str | bytes | bytearray,
        ):
            modules = tuple(
                self._clean_text(entry) for entry in execution_modules if self._clean_text(entry)
            )
            if modules:
                lines.append(f"  Execution Modules: {', '.join(modules)}")
        rationale = self._clean_text(architecture_document.get("decision_rationale"))
        if rationale:
            lines.append(f"  Decision Rationale: {rationale}")
        approval_recommendation = self._clean_text(
            architecture_document.get("approval_recommendation")
        )
        if approval_recommendation:
            lines.append(f"  Approval Recommendation: {approval_recommendation}")
        review_synthesis = architecture_document.get("review_synthesis")
        if isinstance(review_synthesis, Sequence) and not isinstance(
            review_synthesis,
            str | bytes | bytearray,
        ):
            synthesis = tuple(
                self._clean_text(entry) for entry in review_synthesis if self._clean_text(entry)
            )
            if synthesis:
                lines.append(f"  Review Synthesis: {synthesis[0]}")
        review_risks = architecture_document.get("review_risks")
        if isinstance(review_risks, Sequence) and not isinstance(
            review_risks,
            str | bytes | bytearray,
        ):
            risks = tuple(
                self._clean_text(entry) for entry in review_risks if self._clean_text(entry)
            )
            if risks:
                lines.append(f"  Open Risks: {', '.join(risks)}")
        if isinstance(goal_brief_preview, dict):
            goal = self._clean_text(goal_brief_preview.get("goal"))
            if goal:
                lines.append(f"  Goal Brief Preview: {goal}")
        if isinstance(product_execution_mapping, dict):
            summary = self._clean_text(product_execution_mapping.get("summary"))
            if summary:
                lines.append(f"  Product-Execution Traceability: {summary}")
            uncovered_modules = product_execution_mapping.get("uncovered_product_modules")
            if isinstance(uncovered_modules, Sequence) and not isinstance(
                uncovered_modules,
                str | bytes | bytearray,
            ):
                modules = tuple(
                    self._clean_text(entry)
                    for entry in uncovered_modules
                    if self._clean_text(entry)
                )
                if modules:
                    lines.append(f"  Uncovered Product Modules: {', '.join(modules)}")
        return tuple(lines)

    def _render_gate_b_batch_progress(self) -> tuple[str, ...]:
        contracts = self._read_optional_payload("get_task_contracts")
        execution_reports = self._read_optional_payload("get_execution_reports")
        if not isinstance(contracts, Sequence) or isinstance(contracts, str | bytes | bytearray):
            return ()
        if not contracts:
            return ()
        try:
            execution_batches = build_execution_batches(list(contracts))
        except MissionSchedulingError:
            return ()

        reports_by_task_id = {
            str(report.task_id): report
            for report in execution_reports
            if hasattr(report, "task_id")
        }
        lines = ["执行批次："]
        total_batches = len(execution_batches)
        for index, batch in enumerate(execution_batches, start=1):
            batch_payload = [
                reports_by_task_id.get(
                    contract.task_id,
                    {"task_id": contract.task_id, "status": "pending"},
                )
                for contract in batch
            ]
            lines.append(
                render_batch_progress(
                    index,
                    total_batches,
                    batch_payload,
                )
            )
        return tuple(lines)

    def _render_gate_b_checklist(self, review_package: dict[str, Any]) -> tuple[str, ...]:
        checklist = review_package.get("gate_b_checklist")
        if not isinstance(checklist, dict):
            return ()

        lines = ["架构审查清单："]
        for item in checklist.get("requirement_coverage", ()):
            if not isinstance(item, dict):
                continue
            marker = self._coverage_marker(item.get("status"))
            criterion = self._clean_text(item.get("criterion")) or "未命名验收项"
            evidence = item.get("evidence")
            evidence_text = ""
            if isinstance(evidence, Sequence) and not isinstance(evidence, str | bytes | bytearray):
                normalized = tuple(
                    self._clean_text(entry) for entry in evidence if self._clean_text(entry)
                )
                if normalized:
                    evidence_text = f" - {normalized[0]}"
            lines.append(f"  需求覆盖 {marker} {criterion}{evidence_text}")
        for item in checklist.get("documentation_check", ()):
            if not isinstance(item, dict):
                continue
            marker = self._status_marker(item.get("status"))
            label = self._clean_text(item.get("item")) or "未命名文档项"
            lines.append(f"  文档检查 {marker} {label}")
        for item in checklist.get("risk_assessment", ()):
            if not isinstance(item, dict):
                continue
            severity = self._clean_text(item.get("severity")).lower()
            marker = "❌" if severity == "high" else "⚠" if severity == "medium" else "•"
            risk = self._clean_text(item.get("risk")) or "未命名风险"
            source = self._clean_text(item.get("source"))
            suffix = f" ({source})" if source else ""
            lines.append(f"  风险 {marker} {risk}{suffix}")
        return tuple(lines)

    def _render_gate_b_architecture_roles(
        self,
        review_package: dict[str, Any],
    ) -> tuple[str, ...]:
        cards = review_package.get("cards")
        if not isinstance(cards, Sequence) or isinstance(cards, str | bytes | bytearray):
            return ()

        lines = ["Architecture Roles:"]
        for card in cards:
            if not isinstance(card, dict):
                continue
            role = self._clean_text(card.get("role"))
            summary = self._clean_text(card.get("summary"))
            recommendation = self._clean_text(card.get("recommendation"))
            label = role.replace("_", " ").title() if role else "Unknown"
            lines.append(f"  {label}: {summary or 'no summary'}")
            if recommendation:
                lines.append(f"    -> {recommendation}")
        return tuple(lines)

    def _render_gate_b_branch_acceptance(
        self,
        review_package: dict[str, Any],
    ) -> tuple[str, ...]:
        reports = review_package.get("branch_acceptance_reports")
        if not isinstance(reports, Sequence) or isinstance(reports, str | bytes | bytearray):
            return ()

        task_tree = review_package.get("task_tree")
        nodes = task_tree.get("nodes", ()) if isinstance(task_tree, dict) else ()
        node_by_task_id = {
            self._clean_text(node.get("task_id")): node
            for node in nodes
            if isinstance(node, dict)
        }
        qa_reports = review_package.get("qa_reports")
        qa_report_by_task_id = {}
        if isinstance(qa_reports, Sequence) and not isinstance(qa_reports, str | bytes | bytearray):
            qa_report_by_task_id = {
                self._clean_text(report.get("task_id")): report
                for report in qa_reports
                if isinstance(report, dict)
            }

        lines = ["Branch Acceptance:"]
        color = self._supports_color_output()
        for report in reports:
            if not isinstance(report, dict):
                continue
            branch_task_id = self._clean_text(report.get("branch_task_id"))
            branch_node = node_by_task_id.get(branch_task_id, {})
            branch_name = self._clean_text(branch_node.get("name")) or branch_task_id or "branch"
            child_task_ids = report.get("child_task_ids", ())
            subtask_statuses = []
            if isinstance(child_task_ids, Sequence) and not isinstance(
                child_task_ids, str | bytes | bytearray
            ):
                for task_id in child_task_ids:
                    task_key = self._clean_text(task_id)
                    subtask_statuses.append(
                        qa_report_by_task_id.get(
                            task_key,
                            {"task_id": task_key, "status": "pending"},
                        )
                    )
            checks = report.get("checks", ())
            check_items = (
                tuple(check for check in checks if isinstance(check, dict))
                if isinstance(checks, Sequence) and not isinstance(checks, str | bytes | bytearray)
                else ()
            )
            rendered = self._capture_renderer_output(
                render_branch_acceptance,
                branch_name,
                subtask_statuses=subtask_statuses,
                combined_test_result=(
                    self._select_branch_test_result(check_items, report)
                ),
                cross_module_import_check=self._find_named_check(
                    check_items,
                    "cross_module_imports",
                    "cross-module",
                ),
                domain_purity_check=self._find_named_check(
                    check_items,
                    "domain_purity",
                    "domain-purity",
                ),
                color=color,
            )
            lines.extend(self._indent_lines(rendered, prefix="  "))
        return tuple(lines)

    def _render_gate_b_repository_qa(
        self,
        review_package: dict[str, Any],
    ) -> str | None:
        report = review_package.get("repository_qa_report")
        if not isinstance(report, dict):
            return None
        checks = report.get("checks", ())
        check_items = (
            tuple(check for check in checks if isinstance(check, dict))
            if isinstance(checks, Sequence) and not isinstance(checks, str | bytes | bytearray)
            else ()
        )
        fallback_check = {
            "status": report.get("status", "pass"),
            "detail": report.get("summary", ""),
        }
        rendered = self._capture_renderer_output(
            render_repository_qa,
            ruff_check=self._find_named_check(check_items, "ruff_check", "ruff") or fallback_check,
            mypy_check=self._find_named_check(check_items, "mypy_check", "mypy") or fallback_check,
            file_length_violations=self._extract_check_violations(
                self._find_named_check(
                    check_items,
                    "python_file_line_limit",
                    "file_length",
                )
            ),
            bare_except_violations=self._extract_check_violations(
                self._find_named_check(
                    check_items,
                    "bare_except",
                    "no_bare_except",
                )
            ),
            color=self._supports_color_output(),
        )
        summary = self._clean_text(report.get("summary"))
        if not summary:
            return rendered
        return rendered + f"\n  summary: {summary}"

    def _patch_diff_dir_path(self) -> str | None:
        state_root = self.runtime.state_root
        if state_root is None:
            return None
        patch_dir = Path(state_root) / "patches" / self.mission_id
        return self._display_path(patch_dir)

    @staticmethod
    def _capture_renderer_output(
        renderer: Callable[..., str],
        *args: Any,
        **kwargs: Any,
    ) -> str:
        with StringIO() as sink, redirect_stdout(sink):
            return renderer(*args, **kwargs)

    def _write_rendered_lines(self, lines: Sequence[str]) -> None:
        filtered_lines = [line for line in lines if line]
        if not filtered_lines:
            return
        for line in filtered_lines:
            self.out.write(f"{line}\n")
        self.out.write("\n")

    @staticmethod
    def _coverage_marker(status: object) -> str:
        value = InteractiveMissionShell._clean_text(status).lower()
        if value == "covered":
            return "✅"
        if value == "partial":
            return "⚠"
        return "❌"

    @staticmethod
    def _status_marker(status: object) -> str:
        value = InteractiveMissionShell._clean_text(status).lower()
        return "✅" if value in {"pass", "passed", "success", "succeeded", "ok"} else "❌"

    @staticmethod
    def _find_named_check(
        checks: Sequence[dict[str, Any]],
        *candidate_names: str,
    ) -> dict[str, Any] | None:
        normalized_candidates = tuple(
            name.lower().replace("-", "_").replace(" ", "_")
            for name in candidate_names
        )
        for check in checks:
            raw_name = InteractiveMissionShell._clean_text(check.get("name"))
            normalized_name = raw_name.lower().replace("-", "_").replace(" ", "_")
            if any(
                normalized_name == candidate
                or candidate in normalized_name
                or normalized_name in candidate
                for candidate in normalized_candidates
            ):
                return check
        return None

    @staticmethod
    def _select_branch_test_result(
        checks: Sequence[dict[str, Any]],
        report: dict[str, Any],
    ) -> dict[str, Any]:
        for check in checks:
            if InteractiveMissionShell._find_named_check(
                (check,),
                "cross_module_imports",
                "domain_purity",
            ):
                continue
            return check
        return {
            "status": report.get("status", "pending"),
            "summary": report.get("summary", ""),
        }

    @staticmethod
    def _extract_check_violations(check: dict[str, Any] | None) -> tuple[str, ...]:
        if check is None:
            return ()
        status = InteractiveMissionShell._clean_text(check.get("status")).lower()
        if status in {"pass", "passed", "success", "succeeded", "ok"}:
            return ()
        for key in ("violations", "offenders", "paths"):
            payload = check.get(key)
            if isinstance(payload, Sequence) and not isinstance(payload, str | bytes | bytearray):
                values = tuple(
                    InteractiveMissionShell._clean_text(item)
                    for item in payload
                    if InteractiveMissionShell._clean_text(item)
                )
                if values:
                    return values
        detail = InteractiveMissionShell._clean_text(check.get("detail"))
        if not detail:
            return ()
        if ":" in detail:
            detail = detail.split(":", 1)[1].strip()
        return tuple(part.strip() for part in detail.split(",") if part.strip())

    @staticmethod
    def _indent_lines(text: str, *, prefix: str) -> tuple[str, ...]:
        return tuple(f"{prefix}{line}" if line else prefix.rstrip() for line in text.splitlines())

    @staticmethod
    def _clean_text(value: object) -> str:
        if isinstance(value, str):
            return value.strip()
        return str(value).strip() if value is not None else ""

    def _display_path(self, path: Path) -> str:
        resolved_path = path.resolve()
        for anchor in (self.runtime.project_root.resolve(), Path.cwd().resolve()):
            try:
                relative = resolved_path.relative_to(anchor)
            except ValueError:
                continue
            rendered = str(relative)
            return rendered if rendered else "."
        return str(resolved_path)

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
        updated_gate = updated.mission_snapshot.current_gate
        if current_gate != GateName.GATE_B and updated_gate == GateName.GATE_B:
            self._write_gate_b_completion_prompt()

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
