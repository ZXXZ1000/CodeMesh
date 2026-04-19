from __future__ import annotations

import difflib
import inspect
import json
import shlex
from dataclasses import dataclass
from io import StringIO
from typing import Any, cast

from rich.console import Console
from rich.markdown import Markdown

from codemesh.api.services import (
    MissionApiService,
    invoke_brainstorm_markdown,
    invoke_gate_markdown,
    invoke_task_intervention,
)
from codemesh.app import CodeMeshRuntime
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import MissionArtifactError, MissionControlError, MissionControlService
from codemesh.presentation import render_task_tree

WORKSPACE_RECOVERY_ACTIONS = ("retry", "cleanup")
INSPECT_SELECTORS = (
    "organization-blueprint",
    "brief",
    "goal-brief",
    "product-document",
    "architecture-document",
    "memo",
    "option-memo",
    "cards",
    "brainstorm-markdown",
    "gate_packet",
    "gate-markdown",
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


@dataclass(slots=True, frozen=True)
class TuiViewModel:
    mission_id: str
    phase: str
    status: str
    current_gate: str | None
    sidebar_text: str
    main_title: str
    main_text: object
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
    watch_resume_inspect_args: tuple[str, ...] | None = None
    watch_limit: int = TIMELINE_DEFAULT_LIMIT
    watch_filter_mode: str = "all"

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
        except (
            MissionArtifactError,
            MissionControlError,
        ) as exc:
            return TuiCommandResult(
                command=normalized,
                output=(
                    f"error: {exc}\n"
                    "hint: run 'next' for guided actions or 'help' for full commands"
                ),
                view=self.build_view(),
            )

    def _dispatch(self, command: str) -> tuple[str, bool]:
        parts = shlex.split(command)
        verb = parts[0].lstrip(":").lower()
        args = parts[1:]
        if verb in {"quit", "exit"}:
            return "session closed", True
        if verb in {"help", "?"}:
            return self._build_help_text(), False
        if verb == "next":
            return self._build_next_text(), False
        if verb == "missions":
            self.watch_mode = False
            self.focused_inspect_args = None
            self.watch_resume_inspect_args = None
            return self._list_missions(), False
        if verb == "switch":
            target_mission_id = self._required_arg(args, 0, "switch requires <mission_id>")
            self._service.get_mission(target_mission_id)
            self.mission_id = target_mission_id
            self.focused_inspect_args = None
            self.watch_mode = False
            self.watch_resume_inspect_args = None
            return self._build_status_text(), False
        if verb in {"back", "reset"}:
            if self.watch_mode:
                self.watch_mode = False
                resume_args = self.watch_resume_inspect_args
                self.watch_resume_inspect_args = None
                self.focused_inspect_args = resume_args or None
                return "main panel restored from watch mode", False
            self.focused_inspect_args = None
            self.watch_mode = False
            self.watch_resume_inspect_args = None
            return "main panel reset to default focus", False
        if verb == "status":
            self.watch_mode = False
            self.focused_inspect_args = None
            self.watch_resume_inspect_args = None
            return self._build_status_text(), False
        if verb == "watch":
            if not self.watch_mode:
                self.watch_resume_inspect_args = self.focused_inspect_args or ()
            self.watch_filter_mode, self.watch_limit = self._parse_watch_args(args)
            self.watch_mode = True
            self.focused_inspect_args = None
            return (
                f"timeline watch mode enabled (mode={self.watch_filter_mode}, "
                f"last={self.watch_limit})"
            ), False
        if verb == "open-workspace":
            task_id = self._required_arg(args, 0, "open-workspace requires <task_id>")
            payload = self._service.get_task_workspace(self.mission_id, task_id)
            return str(payload["workspace_path"]), False
        if verb == "recover-workspace":
            return self._recover_workspace(args), False
        if verb == "intervene":
            return self._intervene_task(args), False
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
        raise self._unsupported_command_error(verb)

    def _build_help_text(self) -> str:
        next_actions = self._next_actions()
        commands = [
            "status",
            "next",
            "inspect <artifact>",
            "inspect targets",
            "missions",
            "switch <mission_id>",
            "approve",
            "revise <comments>",
            "reject <comments>",
            "approve-all",
            "reject-all",
            "watch [limit|mode] [limit|mode]",
            "back",
        ]
        if self._workspace_command_visible():
            commands.append("open-workspace <task_id>")
        if self._workspace_recovery_command_visible():
            commands.append("recover-workspace <task_id> <retry|cleanup> [comments...]")
        commands.append(
            "intervene <task_id> <manual_fix|retry_with_guidance|skip|abort_branch> [payload...]"
        )
        commands.extend(["help", "quit"])
        lines: list[str] = []
        if next_actions:
            lines.append("next_actions: " + ", ".join(next_actions))
        lines.append("commands: " + ", ".join(commands))
        return "\n".join(lines)

    def _build_next_text(self) -> str:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        current_gate = mission.current_gate.value if mission.current_gate is not None else "none"
        lines = [
            f"next_phase: {mission.phase.value}",
            f"next_gate: {current_gate}",
        ]
        for index, (command, reason) in enumerate(self._next_action_items(), start=1):
            lines.append(f"{index}. {command} - {reason}")
        return "\n".join(lines)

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
            recovery_entries = self._workspace_recovery_entries(workspace_entries)
            if recovery_entries:
                lines.append("workspace_recovery: " + ",".join(recovery_entries))
        operations_summary = self._service.get_operations_summary(self.mission_id)
        lines.append(
            "operations: "
            f"total={self._operation_summary_count(operations_summary, 'total_count')}, "
            f"traces={self._operation_summary_count(operations_summary, 'trace_count')}, "
            f"succeeded={self._operation_summary_count(operations_summary, 'succeeded_count')}, "
            f"failed={self._operation_summary_count(operations_summary, 'failed_count')}, "
            f"blocked={self._operation_summary_count(operations_summary, 'blocked_count')}"
        )
        next_actions = self._next_actions()
        if next_actions:
            lines.append("next_actions: " + ",".join(next_actions))
        return "\n".join(lines)

    def _build_timeline_text(self, *, limit: int = 20, mode: str = "all") -> str:
        events = list(self._service.get_timeline(self.mission_id))
        if mode != "all":
            events = [
                event
                for event in events
                if self._timeline_matches_watch_mode(event, mode=mode)
            ]
        if not events:
            return "timeline is empty"
        lines = []
        for event in events[-limit:]:
            payload = json.dumps(
                self._to_payload(event.payload),
                ensure_ascii=False,
                sort_keys=True,
            )
            payload = self._truncate_text(payload, limit=TIMELINE_PAYLOAD_PREVIEW_CHARS)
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

    def _build_main_panel(self) -> tuple[str, object]:
        if self.watch_mode:
            return (
                "Timeline Watch",
                self._build_timeline_text(
                    limit=self.watch_limit,
                    mode=self.watch_filter_mode,
                ),
            )
        inspect_args = self.focused_inspect_args or self._default_inspect_args()
        title, payload = self._resolve_inspect_payload(list(inspect_args))
        selector = inspect_args[0] if inspect_args else ""
        return title, self._render_inspect_payload(selector, payload)

    def _default_inspect_args(self) -> tuple[str, ...]:
        record = self._service.get_mission(self.mission_id)
        mission = record.mission_snapshot
        if mission.current_gate == GateName.GATE_C:
            return self._default_proposal_focus_args()
        if mission.current_gate is not None:
            return ("gate_packet",)
        diagnosis_focus_args = self._diagnosis_focus_args()
        if diagnosis_focus_args is not None:
            return diagnosis_focus_args
        if self._workspace_recovery_command_visible():
            return ("workspaces",)
        if mission.phase.value in {"executing", "gate_b_pending"}:
            return ("task_tree",)
        if mission.phase.value in {"governing", "completed"}:
            return ("proposals",)
        return ("goal-brief",)

    def _build_actions_text(self) -> str:
        record = self._service.get_mission(self.mission_id)
        actions = [
            "status",
            "next",
            "inspect goal-brief",
            "inspect brainstorm-markdown",
            self._main_panel_command(),
            self._proposal_inspect_command(),
            "inspect repository-qa",
            "inspect task-interventions",
            "inspect runtime-health",
            "inspect runtime-layout",
            "inspect workspaces",
            "inspect operations-diagnosis",
            "inspect operations-traces",
            self._trace_tree_inspect_command(),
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
        actions.extend(self._workspace_open_commands())
        actions.extend(self._workspace_recovery_commands())
        actions.extend(["switch <mission_id>", "help", "quit"])
        return "\n".join(dict.fromkeys(actions))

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
                    for proposal in self._to_payload(self._service.get_proposals(self.mission_id))
                    if isinstance(proposal, dict) and proposal.get("status") == "pending"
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
                actions.append(("inspect gate-markdown", "直接阅读当前 Gate 的人类审阅文档"))
        else:
            if mission.phase.value in {"executing", "gate_b_pending"}:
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

    def _inspect(self, args: list[str]) -> str:
        if not args:
            raise MissionControlError("inspect requires an artifact selector")
        _title, payload = self._resolve_inspect_payload(args)
        self.watch_mode = False
        self.watch_resume_inspect_args = None
        self.focused_inspect_args = tuple(args)
        return self._render_inspect_payload(args[0], payload)

    def _recover_workspace(self, args: list[str]) -> str:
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
            raise MissionControlError(f"recover-workspace action must be one of: {allowed}")
        comments = " ".join(args[2:]).strip() or None
        raw_payload = self._invoke_workspace_recovery(
            task_id=task_id,
            action=action,
            comments=comments,
        )
        payload = self._normalize_workspace_recovery_payload(task_id, raw_payload)
        self.watch_mode = False
        self.watch_resume_inspect_args = None
        self.focused_inspect_args = ("workspaces",)
        return self._serialize(payload)

    def _intervene_task(self, args: list[str]) -> str:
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
            raise MissionControlError(f"intervene action must be one of: {allowed}")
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
        self.watch_mode = False
        self.watch_resume_inspect_args = None
        self.focused_inspect_args = ("task-interventions",)
        return self._serialize(intervention_payload)

    def _resolve_inspect_payload(self, args: list[str]) -> tuple[str, Any]:
        selector = args[0].lower()
        payload: Any
        if selector in {
            "organization-blueprint",
            "organization_blueprint",
            "organization",
        }:
            title = "Organization Blueprint"
            payload = self._service.get_organization_blueprint()
        elif selector == "brief":
            title = "Mission Brief"
            payload = self._service.get_brief(self.mission_id)
        elif selector in {"goal-brief", "goal_brief", "goalbrief"}:
            title = "Goal Brief"
            payload = self._service.get_goal_brief(self.mission_id)
        elif selector in {"product-document", "product_document", "productdocument"}:
            title = "Product Document"
            payload = self._service.get_product_document(self.mission_id)
        elif selector in {
            "architecture-document",
            "architecture_document",
            "architecturedocument",
        }:
            title = "Architecture Document"
            payload = self._service.get_architecture_document(self.mission_id)
        elif selector in {"memo", "option-memo", "option_memo"}:
            title = "Option Memo"
            payload = self._service.get_option_memo(self.mission_id)
        elif selector == "cards":
            title = "Viewpoint Cards"
            payload = self._service.get_cards(self.mission_id)
        elif selector in {
            "brainstorm",
            "brainstorm-markdown",
            "brainstorm_markdown",
            "brainstorm-md",
            "brainstorm_md",
        }:
            title = "Brainstorm Markdown"
            payload = invoke_brainstorm_markdown(
                cast(MissionApiService, self._service),
                self.mission_id,
            )
        elif selector in {"gate", "gate-packet", "gate_packet"}:
            record = self._service.get_mission(self.mission_id)
            if record.mission_snapshot.current_gate is None:
                raise MissionControlError("mission is not waiting on a gate")
            title = "Gate Packet"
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
            title = "Gate Markdown"
            payload = invoke_gate_markdown(
                cast(MissionApiService, self._service),
                self.mission_id,
                current_gate,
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
        elif selector in {
            "module_delivery_bundles",
            "module-delivery-bundles",
            "module-bundles",
        }:
            title = "Module Delivery Bundles"
            payload = self._service.get_module_delivery_bundles(self.mission_id)
        elif selector in {"task-interventions", "task_interventions", "interventions"}:
            title = "Task Interventions"
            payload = self._service.get_task_interventions(self.mission_id)
        elif selector in {"upward-review-chain", "upward_review_chain", "review-chain"}:
            title = "Upward Review Chain"
            payload = self._service.get_upward_review_chain(self.mission_id)
        elif selector in {"runtime-health", "runtime_health"}:
            title = "Runtime Health"
            payload = self._service.get_runtime_health(self.mission_id)
        elif selector in {"runtime-layout", "runtime_layout"}:
            title = "Runtime Layout"
            payload = self._service.get_runtime_layout(self.mission_id)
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
        elif selector in {"operations_diagnosis", "operations-diagnosis"}:
            title = "Operations Diagnosis"
            payload = self._read_operations_diagnosis()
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
        elif selector in {"targets", "help"}:
            title = "Inspect Targets"
            payload = {"selectors": INSPECT_SELECTORS}
        else:
            raise self._unsupported_inspect_selector_error(selector)
        return title, payload

    def _read_operations_diagnosis(self) -> dict[str, Any]:
        diagnosis_reader = getattr(self._service, "get_operations_diagnosis", None)
        if callable(diagnosis_reader):
            diagnosis_payload = self._to_payload(diagnosis_reader(self.mission_id))
            if isinstance(diagnosis_payload, dict):
                return diagnosis_payload
        summary_payload = self._to_payload(self._service.get_operations_summary(self.mission_id))
        if isinstance(summary_payload, dict):
            return self._extract_operations_diagnosis(summary_payload)
        return self._extract_operations_diagnosis(summary_payload)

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
        self.watch_resume_inspect_args = None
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
        self.watch_resume_inspect_args = None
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
        self.watch_resume_inspect_args = None
        return self._build_status_text()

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

    def _workspace_recovery_commands(self) -> list[str]:
        entries = self._service.list_task_workspaces(self.mission_id)
        commands: list[str] = []
        for entry in entries:
            task_id = str(entry["task_id"])
            for action in self._workspace_entry_recovery_actions(entry):
                commands.append(f"recover-workspace {task_id} {action}")
        return commands

    @classmethod
    def _workspace_entry_recovery_actions(cls, entry: dict[str, object]) -> tuple[str, ...]:
        metadata = cls._entry_metadata(entry)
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
        metadata = CodeMeshTuiPresenter._entry_metadata(entry)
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
        metadata = CodeMeshTuiPresenter._entry_metadata(entry)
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

    def _workspace_open_commands(self) -> list[str]:
        commands: list[str] = []
        for entry in self._service.list_task_workspaces(self.mission_id):
            if self._workspace_entry_is_openable(entry):
                commands.append(f"open-workspace {entry['task_id']}")
        return commands

    def _proposal_inspect_command(self) -> str:
        focus_args = self._default_proposal_focus_args()
        return f"inspect {' '.join(focus_args)}"

    def _trace_tree_inspect_command(self) -> str:
        diagnosis = self._read_operations_diagnosis()
        trace_id = diagnosis.get("latest_trace_id")
        if isinstance(trace_id, str) and trace_id:
            return f"inspect operation-trace {trace_id}"
        return "inspect operations-traces"

    def _main_panel_command(self) -> str:
        inspect_args = self.focused_inspect_args or self._default_inspect_args()
        return f"inspect {' '.join(inspect_args)}"

    def command_for_button(self, button_id: str | None) -> str | None:
        if button_id is None:
            return None
        mapping = {
            "action-status": "status",
            "action-next": "next",
            "action-inspect-brief": "inspect goal-brief",
            "action-inspect-gate": self._main_panel_command()
            if self._service.get_mission(self.mission_id).mission_snapshot.current_gate is not None
            else "status",
            "action-inspect-proposals": self._proposal_inspect_command(),
            "action-inspect-repository-qa": "inspect repository-qa",
            "action-inspect-workspaces": "inspect workspaces",
            "action-inspect-traces": "inspect operations-traces",
            "action-inspect-trace-tree": self._trace_tree_inspect_command(),
            "action-workspace-recovery": next(
                iter(self._workspace_recovery_commands()),
                "inspect workspaces",
            ),
            "action-approve": "approve",
            "action-revise": "revise",
            "action-reject": "reject",
            "action-watch": "watch",
            "action-back": "back",
            "action-help": "help",
            "action-quit": "quit",
        }
        return mapping.get(button_id)

    def _available_commands(self) -> tuple[str, ...]:
        commands = [
            "status",
            "next",
            "inspect",
            "missions",
            "switch",
            "approve",
            "revise",
            "reject",
            "approve-all",
            "reject-all",
            "watch",
            "back",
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
        event: Any,
        *,
        mode: str,
    ) -> bool:
        if mode == "all":
            return True
        if mode != "failures":
            return True
        event_type = str(getattr(event, "event_type", "")).lower()
        if any(
            token in event_type
            for token in ("fail", "blocked", "error", "reject", "abort")
        ):
            return True
        payload = CodeMeshTuiPresenter._to_payload(getattr(event, "payload", None))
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
                    "inspect operations-summary",
                    "inspect operations-traces",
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
                "inspect operations-summary",
                "inspect operations-traces",
                "inspect timeline",
            ),
        }

    def _normalize_workspace_recovery_payload(
        self,
        task_id: str,
        payload: Any,
    ) -> Any:
        if self._workspace_payload_is_complete(payload):
            return payload
        workspace_payload = self._service.get_task_workspace(self.mission_id, task_id)
        if self._workspace_payload_is_complete(workspace_payload):
            return workspace_payload
        return payload

    @staticmethod
    def _workspace_payload_is_complete(payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        required_fields = {
            "lifecycle_status",
            "recommended_action",
            "recovery_hint",
        }
        return required_fields.issubset(payload)

    def _invoke_workspace_recovery(
        self,
        *,
        task_id: str,
        action: str,
        comments: str | None,
    ) -> Any:
        method = self._service.recover_task_workspace
        parameters = inspect.signature(method).parameters
        kwargs: dict[str, Any] = {"action": action}
        if "comments" in parameters:
            kwargs["comments"] = comments
        if "decided_by" in parameters:
            kwargs["decided_by"] = "human_founder"
        return method(self.mission_id, task_id, **kwargs)

    def _default_proposal_focus_args(self) -> tuple[str, ...]:
        proposals = self._to_payload(self._service.get_proposals(self.mission_id))
        pending_proposal_ids = [
            str(proposal.get("proposal_id"))
            for proposal in proposals
            if isinstance(proposal, dict)
            and isinstance(proposal.get("proposal_id"), str)
            and proposal.get("status") == "pending"
        ]
        if len(pending_proposal_ids) == 1:
            return ("proposal", pending_proposal_ids[0])
        return ("proposals",)

    def _diagnosis_focus_args(self) -> tuple[str, ...] | None:
        diagnosis = self._read_operations_diagnosis()
        recommended_surface = diagnosis.get("recommended_surface")
        latest_trace_id = diagnosis.get("latest_trace_id")
        if recommended_surface == "operation_trace_tree" and isinstance(latest_trace_id, str):
            return ("operations_trace", latest_trace_id)
        if recommended_surface == "repository_qa_report":
            return ("repository_qa",)
        if recommended_surface == "execution_reports":
            return ("reports",)
        if recommended_surface == "governance":
            return self._default_proposal_focus_args()
        return None

    def _serialize(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(self._to_payload(value), ensure_ascii=False, indent=2)

    def _render_inspect_payload(self, selector: str, payload: Any) -> str:
        normalized_selector = self._normalize_inspect_selector(selector)
        if normalized_selector == "task-tree":
            return self._render_task_tree_payload(payload)
        if self._should_render_markdown(normalized_selector, payload):
            return self._render_markdown_payload(payload)
        return self._serialize(payload)

    @staticmethod
    def _normalize_inspect_selector(selector: str) -> str:
        return selector.strip().lower().replace("_", "-")

    def _should_render_markdown(self, selector: str, payload: Any) -> bool:
        if not isinstance(payload, str):
            return False
        return selector in {"brainstorm", "brainstorm-markdown", "brainstorm-md"} or (
            selector.startswith("gate")
            and selector not in {"gate", "gate-packet"}
        )

    @staticmethod
    def _render_markdown_payload(markdown_text: str) -> str:
        capture = StringIO()
        console = Console(
            file=capture,
            record=True,
            width=100,
            force_terminal=False,
            color_system=None,
        )
        console.print(Markdown(markdown_text))
        return console.export_text(styles=False).rstrip()

    def _render_task_tree_payload(self, task_tree: Any) -> str:
        return render_task_tree(
            task_tree,
            contracts=self._read_optional_payload("get_task_contracts"),
            execution_reports=self._read_optional_payload("get_execution_reports"),
            branch_acceptance_reports=self._read_optional_payload("get_branch_acceptance_reports"),
            color=False,
        )

    def _read_optional_payload(self, method_name: str) -> Any:
        reader = getattr(self._service, method_name, None)
        if not callable(reader):
            return ()
        return reader(self.mission_id)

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
