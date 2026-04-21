from __future__ import annotations

import argparse
import json
import shlex
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO, cast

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
from codemesh.api.shell import InteractiveMissionShell
from codemesh.app import CodeMeshRuntime, ExecutorProtocol, build_runtime
from codemesh.diagnostics import render_doctor_report, run_doctor
from codemesh.execution import CodexCliExecutor, CommandCodexExecutor
from codemesh.gates import GateAction, GateDecision, GateName
from codemesh.missions import (
    MissionArtifactError,
    MissionControlError,
    MissionControlService,
    MissionNotFoundError,
    MissionRecord,
)
from codemesh.planning import PlanTemplate

DEFAULT_STATE_DIRNAME = ".codemesh"
PromptInput = Callable[[str], str]
INSPECT_TARGETS = (
    "organization-blueprint",
    "brief",
    "goal-brief",
    "product-document",
    "architecture-document",
    "product-execution-mapping",
    "cards",
    "brainstorm-markdown",
    "option-memo",
    "acceptance",
    "governance",
    "decision-log",
    "failure-registry",
    "proposals",
    "artifacts",
    "task-tree",
    "task-contracts",
    "execution-reports",
    "qa-reports",
    "branch-acceptance-reports",
    "module-delivery-bundles",
    "repository-qa-report",
    "task-interventions",
    "upward-review-chain",
    "runtime-health",
    "runtime-layout",
    "workspaces",
    "timeline",
    "operations",
    "operations-summary",
    "operations-diagnosis",
    "operations-traces",
    "operation-trace-tree",
    "gate-markdown",
    "gate-markdown-audit",
    "patch",
)
PLAN_TEMPLATE_CHOICES = tuple(template.value for template in PlanTemplate)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codemesh",
        description="Drive the minimal CodeMesh mission workflow from the command line.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    start_parser = subparsers.add_parser(
        "start",
        help="Start an interactive mission shell for a new mission.",
    )
    start_parser.add_argument("requirement", help="Natural language mission requirement")
    _add_module_arguments(start_parser)
    _add_plan_template_argument(start_parser)
    _add_runtime_root_arguments(start_parser)
    _add_executor_argument(start_parser)

    resume_parser = subparsers.add_parser(
        "resume",
        help="Resume an interactive mission shell for an existing mission.",
    )
    resume_parser.add_argument("mission_id")
    _add_runtime_root_arguments(resume_parser)
    _add_executor_argument(resume_parser)

    tui_parser = subparsers.add_parser(
        "tui",
        help="Launch the formal Textual mission desk.",
    )
    tui_subparsers = tui_parser.add_subparsers(dest="tui_command", required=True)

    tui_start_parser = tui_subparsers.add_parser(
        "start",
        help="Create a mission and launch the Textual TUI.",
    )
    tui_start_parser.add_argument("requirement", help="Natural language mission requirement")
    _add_module_arguments(tui_start_parser)
    _add_plan_template_argument(tui_start_parser)
    _add_runtime_root_arguments(tui_start_parser)
    _add_executor_argument(tui_start_parser)

    tui_resume_parser = tui_subparsers.add_parser(
        "resume",
        help="Resume a mission in the Textual TUI.",
    )
    tui_resume_parser.add_argument("mission_id")
    _add_runtime_root_arguments(tui_resume_parser)
    _add_executor_argument(tui_resume_parser)

    subparsers.add_parser(
        "doctor",
        help="Run local CodeMesh environment diagnostics.",
    )

    mission_parser = subparsers.add_parser("mission", help="Run mission workflows")
    mission_subparsers = mission_parser.add_subparsers(dest="mission_command", required=True)

    auto_parser = mission_subparsers.add_parser(
        "auto",
        help="Create a mission and automatically approve Gate A and Gate B.",
    )
    auto_parser.add_argument("requirement", help="Natural language mission requirement")
    _add_module_arguments(auto_parser)
    _add_plan_template_argument(auto_parser)
    _add_runtime_root_arguments(auto_parser)
    _add_executor_argument(auto_parser)
    auto_parser.add_argument("--json", action="store_true", dest="json_output")

    drive_parser = mission_subparsers.add_parser(
        "drive",
        help="Create a mission, stop at gates, and apply decisions in one process.",
    )
    drive_parser.add_argument("requirement", help="Natural language mission requirement")
    _add_module_arguments(drive_parser)
    _add_plan_template_argument(drive_parser)
    drive_parser.add_argument(
        "--gate-a",
        choices=[action.value for action in GateAction],
        dest="gate_a_action",
        default=None,
        help="Apply Gate A decision without prompting.",
    )
    drive_parser.add_argument(
        "--gate-b",
        choices=[action.value for action in GateAction],
        dest="gate_b_action",
        default=None,
        help="Apply Gate B decision without prompting when Gate B is reached.",
    )
    drive_parser.add_argument(
        "--gate-c",
        choices=[action.value for action in (GateAction.APPROVE, GateAction.REJECT)],
        dest="gate_c_action",
        default=None,
        help="Apply Gate C proposal decisions without prompting when Gate C is reached.",
    )
    _add_runtime_root_arguments(drive_parser)
    _add_executor_argument(drive_parser)
    drive_parser.add_argument("--json", action="store_true", dest="json_output")

    create_parser = mission_subparsers.add_parser(
        "create",
        help="Create a mission and persist it at Gate A pending.",
    )
    create_parser.add_argument("requirement", help="Natural language mission requirement")
    _add_module_arguments(create_parser)
    _add_plan_template_argument(create_parser)
    _add_runtime_root_arguments(create_parser)
    create_parser.add_argument("--json", action="store_true", dest="json_output")

    gate_parser = mission_subparsers.add_parser(
        "gate",
        help="Apply a persisted Gate A/B decision to a mission.",
    )
    gate_parser.add_argument("mission_id")
    gate_parser.add_argument("gate_name", choices=[GateName.GATE_A.value, GateName.GATE_B.value])
    gate_parser.add_argument("action", choices=[action.value for action in GateAction])
    gate_parser.add_argument("--comments", default=None)
    _add_runtime_root_arguments(gate_parser)
    _add_executor_argument(gate_parser)
    gate_parser.add_argument("--json", action="store_true", dest="json_output")

    proposal_parser = mission_subparsers.add_parser(
        "proposal",
        help="Apply a persisted Gate C proposal decision to a mission.",
    )
    proposal_parser.add_argument("mission_id")
    proposal_parser.add_argument("proposal_id")
    proposal_parser.add_argument(
        "action",
        choices=[action.value for action in (GateAction.APPROVE, GateAction.REJECT)],
    )
    proposal_parser.add_argument("--comments", default=None)
    _add_runtime_root_arguments(proposal_parser)
    proposal_parser.add_argument("--json", action="store_true", dest="json_output")

    gate_package_parser = mission_subparsers.add_parser(
        "gate-package",
        help="Show the review package for a specific Gate A/B/C.",
    )
    gate_package_parser.add_argument("mission_id")
    gate_package_parser.add_argument(
        "gate_name",
        choices=[GateName.GATE_A.value, GateName.GATE_B.value, GateName.GATE_C.value],
    )
    gate_package_parser.add_argument(
        "--markdown-view",
        choices=("human", "audit"),
        default=None,
        help="Return the gate markdown surface instead of the structured gate packet.",
    )
    _add_runtime_root_arguments(gate_package_parser)
    gate_package_parser.add_argument("--json", action="store_true", dest="json_output")

    inspect_parser = mission_subparsers.add_parser(
        "inspect",
        help="Inspect a mission artifact payload through a single CLI entry point.",
    )
    inspect_parser.add_argument("mission_id")
    inspect_parser.add_argument("target", choices=INSPECT_TARGETS)
    inspect_parser.add_argument(
        "--task-id",
        default=None,
        help="Required when target=patch.",
    )
    inspect_parser.add_argument(
        "--trace-id",
        default=None,
        help="Required when target=operation-trace-tree.",
    )
    _add_runtime_root_arguments(inspect_parser)
    inspect_parser.add_argument("--json", action="store_true", dest="json_output")

    patch_parser = mission_subparsers.add_parser(
        "patch",
        help="Read the stored unified diff patch for a task execution artifact.",
    )
    patch_parser.add_argument("mission_id")
    patch_parser.add_argument("task_id")
    _add_runtime_root_arguments(patch_parser)
    patch_parser.add_argument("--json", action="store_true", dest="json_output")

    workspace_parser = mission_subparsers.add_parser(
        "workspace",
        help="Read the stored workspace path for a task execution artifact.",
    )
    workspace_parser.add_argument("mission_id")
    workspace_parser.add_argument("task_id")
    _add_runtime_root_arguments(workspace_parser)
    workspace_parser.add_argument("--json", action="store_true", dest="json_output")

    workspace_recover_parser = mission_subparsers.add_parser(
        "workspace-recover",
        help="Apply a workspace recovery action for a task execution artifact.",
    )
    workspace_recover_parser.add_argument("mission_id")
    workspace_recover_parser.add_argument("task_id")
    workspace_recover_parser.add_argument("action", choices=WORKSPACE_RECOVERY_ACTIONS)
    workspace_recover_parser.add_argument("--comments", default=None)
    workspace_recover_parser.add_argument("--decided-by", default="human_founder")
    _add_runtime_root_arguments(workspace_recover_parser)
    workspace_recover_parser.add_argument("--json", action="store_true", dest="json_output")

    intervene_parser = mission_subparsers.add_parser(
        "intervene",
        help="Apply a task intervention action for a mission task.",
    )
    intervene_parser.add_argument("mission_id")
    intervene_parser.add_argument("task_id")
    intervene_parser.add_argument(
        "action",
        choices=("manual_fix", "retry_with_guidance", "skip", "abort_branch"),
    )
    intervene_parser.add_argument("--guidance", default=None)
    intervene_parser.add_argument("--patch-content", default=None)
    intervene_parser.add_argument("--decided-by", default="human_founder")
    _add_runtime_root_arguments(intervene_parser)
    intervene_parser.add_argument("--json", action="store_true", dest="json_output")

    list_parser = mission_subparsers.add_parser(
        "list",
        help="List missions from the persisted state root.",
    )
    _add_runtime_root_arguments(list_parser)
    list_parser.add_argument("--json", action="store_true", dest="json_output")

    doctor_parser = mission_subparsers.add_parser(
        "doctor",
        help="Run runtime health diagnostics for one mission or all persisted missions.",
    )
    doctor_parser.add_argument("mission_id", nargs="?", default=None)
    doctor_parser.add_argument(
        "--fail-on-critical",
        action="store_true",
        dest="fail_on_critical",
        help="Return non-zero when any runtime health report is critical.",
    )
    _add_runtime_root_arguments(doctor_parser)
    doctor_parser.add_argument("--json", action="store_true", dest="json_output")

    show_parser = mission_subparsers.add_parser(
        "show",
        help="Show a persisted mission and its artifacts.",
    )
    show_parser.add_argument("mission_id")
    _add_runtime_root_arguments(show_parser)
    show_parser.add_argument("--json", action="store_true", dest="json_output")
    return parser


def _add_runtime_root_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project-root",
        default=".",
        help="Target codebase root that CodeMesh should inspect and modify.",
    )
    parser.add_argument(
        "--state-root",
        default=None,
        help="Directory used for CodeMesh runtime state. Defaults to <project_root>/.codemesh.",
    )


def _add_module_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--module", help="Preferred single module name", default=None)
    parser.add_argument(
        "--modules",
        nargs="+",
        default=None,
        help="Preferred module list for multi-module planning.",
    )


def _add_plan_template_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--plan-template",
        choices=PLAN_TEMPLATE_CHOICES,
        default=None,
        help="Preferred deterministic planning template override.",
    )


def _add_executor_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--executor-command",
        default=None,
        help=(
            "Shell-style command string for an external executor. "
            "When omitted, CodeMesh uses the stub executor."
        ),
    )
    parser.add_argument(
        "--executor-protocol",
        choices=("raw_request", "codemesh_v1"),
        default="raw_request",
        help="Envelope protocol used when invoking --executor-command.",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "start":
        return _run_start(
            args.requirement,
            module=args.module,
            modules=_normalize_modules_argument(args.modules),
            plan_template=args.plan_template,
            project_root=args.project_root,
            state_root=args.state_root,
            executor_command=args.executor_command,
            executor_protocol=args.executor_protocol,
        )
    if args.command == "resume":
        return _run_resume(
            args.mission_id,
            project_root=args.project_root,
            state_root=args.state_root,
            executor_command=args.executor_command,
            executor_protocol=args.executor_protocol,
        )
    if args.command == "doctor":
        return _run_environment_doctor()
    if args.command == "tui":
        if args.tui_command == "start":
            return _run_tui_start(
                args.requirement,
                module=args.module,
                modules=_normalize_modules_argument(args.modules),
                plan_template=args.plan_template,
                project_root=args.project_root,
                state_root=args.state_root,
                executor_command=args.executor_command,
                executor_protocol=args.executor_protocol,
            )
        if args.tui_command == "resume":
            return _run_tui_resume(
                args.mission_id,
                project_root=args.project_root,
                state_root=args.state_root,
                executor_command=args.executor_command,
                executor_protocol=args.executor_protocol,
            )
        parser.error("unsupported tui command")

    if args.command != "mission":
        parser.error("unsupported command")

    if args.mission_command == "auto":
        return _run_auto(
            args.requirement,
            module=args.module,
            modules=_normalize_modules_argument(args.modules),
            plan_template=args.plan_template,
            project_root=args.project_root,
            state_root=args.state_root,
            executor_command=args.executor_command,
            executor_protocol=args.executor_protocol,
            json_output=args.json_output,
        )
    if args.mission_command == "drive":
        return _run_drive(
            args.requirement,
            module=args.module,
            modules=_normalize_modules_argument(args.modules),
            plan_template=args.plan_template,
            gate_a_action=args.gate_a_action,
            gate_b_action=args.gate_b_action,
            gate_c_action=args.gate_c_action,
            project_root=args.project_root,
            state_root=args.state_root,
            executor_command=args.executor_command,
            executor_protocol=args.executor_protocol,
            json_output=args.json_output,
        )
    if args.mission_command == "create":
        return _run_create(
            args.requirement,
            module=args.module,
            modules=_normalize_modules_argument(args.modules),
            plan_template=args.plan_template,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "gate":
        return _run_gate(
            args.mission_id,
            gate_name=args.gate_name,
            action=args.action,
            comments=args.comments,
            project_root=args.project_root,
            state_root=args.state_root,
            executor_command=args.executor_command,
            executor_protocol=args.executor_protocol,
            json_output=args.json_output,
        )
    if args.mission_command == "proposal":
        return _run_proposal(
            args.mission_id,
            args.proposal_id,
            action=args.action,
            comments=args.comments,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "gate-package":
        return _run_gate_package(
            args.mission_id,
            gate_name=args.gate_name,
            markdown_view=args.markdown_view,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "inspect":
        return _run_inspect(
            args.mission_id,
            target=args.target,
            task_id=args.task_id,
            trace_id=args.trace_id,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "patch":
        return _run_patch(
            args.mission_id,
            args.task_id,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "workspace":
        return _run_workspace(
            args.mission_id,
            args.task_id,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "workspace-recover":
        return _run_workspace_recover(
            args.mission_id,
            args.task_id,
            action=args.action,
            comments=args.comments,
            decided_by=args.decided_by,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "intervene":
        return _run_intervene(
            args.mission_id,
            args.task_id,
            action=args.action,
            guidance=args.guidance,
            patch_content=args.patch_content,
            decided_by=args.decided_by,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "list":
        return _run_list(
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "doctor":
        return _run_doctor(
            mission_id=args.mission_id,
            fail_on_critical=args.fail_on_critical,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )
    if args.mission_command == "show":
        return _run_show(
            args.mission_id,
            project_root=args.project_root,
            state_root=args.state_root,
            json_output=args.json_output,
        )

    parser.error("unsupported mission command")
    return 2


def _run_auto(
    requirement: str,
    *,
    module: str | None,
    modules: tuple[str, ...] | None = None,
    plan_template: str | None = None,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    _validate_module_selection(module=module, modules=modules)
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    service = runtime.mission_control_service
    record = service.create_and_run(
        requirement,
        module=module,
        modules=modules,
        plan_template=plan_template,
    )
    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_start(
    requirement: str,
    *,
    module: str | None,
    modules: tuple[str, ...] | None = None,
    plan_template: str | None = None,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
    out: TextIO | None = None,
    prompt_input: PromptInput = input,
) -> int:
    active_out = out or sys.stdout
    _validate_module_selection(module=module, modules=modules)
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    record = runtime.mission_control_service.create_mission(
        requirement,
        module=module,
        modules=modules,
        plan_template=plan_template,
    )
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
        out=active_out,
        prompt_input=prompt_input,
        show_entry_gate_prompt=True,
    )
    return shell.run()


def _run_resume(
    mission_id: str,
    *,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
    out: TextIO | None = None,
    prompt_input: PromptInput = input,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    runtime.mission_control_service.get_mission(mission_id)
    shell = InteractiveMissionShell(
        runtime=runtime,
        mission_id=mission_id,
        out=active_out,
        prompt_input=prompt_input,
    )
    return shell.run()


def _run_tui_start(
    requirement: str,
    *,
    module: str | None,
    modules: tuple[str, ...] | None = None,
    plan_template: str | None = None,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
) -> int:
    _validate_module_selection(module=module, modules=modules)
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    record = runtime.mission_control_service.create_mission(
        requirement,
        module=module,
        modules=modules,
        plan_template=plan_template,
    )
    return _launch_textual_ui(
        runtime=runtime,
        mission_id=record.mission_snapshot.mission_id,
    )


def _run_tui_resume(
    mission_id: str,
    *,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
) -> int:
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    runtime.mission_control_service.get_mission(mission_id)
    return _launch_textual_ui(runtime=runtime, mission_id=mission_id)


def _run_environment_doctor(
    *,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    report = run_doctor()
    active_out.write(render_doctor_report(report))
    return 1 if report.has_failures else 0


def _run_create(
    requirement: str,
    *,
    module: str | None,
    modules: tuple[str, ...] | None = None,
    plan_template: str | None = None,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    _validate_module_selection(module=module, modules=modules)
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    service = runtime.mission_control_service
    record = service.create_mission(
        requirement,
        module=module,
        modules=modules,
        plan_template=plan_template,
    )
    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_drive(
    requirement: str,
    *,
    module: str | None,
    modules: tuple[str, ...] | None = None,
    plan_template: str | None = None,
    gate_a_action: str | None,
    gate_b_action: str | None,
    gate_c_action: str | None,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
    json_output: bool,
    out: TextIO | None = None,
    prompt_input: PromptInput = input,
) -> int:
    active_out = out or sys.stdout
    _validate_module_selection(module=module, modules=modules)
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    service = runtime.mission_control_service
    record = service.create_mission(
        requirement,
        module=module,
        modules=modules,
        plan_template=plan_template,
    )
    mission_id = record.mission_snapshot.mission_id

    gate_a_choice = gate_a_action or _prompt_for_gate("Gate A", prompt_input)
    record = service.decide_gate(
        mission_id,
        GateDecision(gate=GateName.GATE_A, action=GateAction(gate_a_choice)),
        module=module,
        modules=modules,
    )

    if record.mission_snapshot.current_gate == GateName.GATE_B:
        gate_b_choice = gate_b_action or _prompt_for_gate("Gate B", prompt_input)
        record = service.decide_gate(
            mission_id,
            GateDecision(gate=GateName.GATE_B, action=GateAction(gate_b_choice)),
        )

    if record.mission_snapshot.current_gate == GateName.GATE_C:
        gate_c_choice = gate_c_action or _prompt_for_gate(
            "Gate C",
            prompt_input,
            allowed_actions=(GateAction.APPROVE, GateAction.REJECT),
        )
        for proposal in service.get_proposals(mission_id):
            if proposal.status.value != "pending":
                continue
            record = service.decide_proposal(
                mission_id,
                proposal.proposal_id,
                action=GateAction(gate_c_choice),
            )

    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_gate(
    mission_id: str,
    *,
    gate_name: str,
    action: str,
    comments: str | None,
    project_root: str,
    state_root: str | None,
    executor_command: str | None,
    executor_protocol: ExecutorProtocol = "raw_request",
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(
        project_root=project_root,
        state_root=state_root,
        executor_command=executor_command,
        executor_protocol=executor_protocol,
    )
    service = runtime.mission_control_service
    mission = service.get_mission(mission_id).mission_snapshot
    current_gate = mission.current_gate
    if current_gate is None:
        raise SystemExit("mission is not waiting on a gate")
    if current_gate.value != gate_name:
        raise SystemExit(
            f"mission is waiting on {current_gate.value!r}, not {gate_name!r}"
        )
    record = service.decide_gate(
        mission_id,
        GateDecision(
            gate=GateName(gate_name),
            action=GateAction(action),
            comments=comments,
        ),
    )
    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_proposal(
    mission_id: str,
    proposal_id: str,
    *,
    action: str,
    comments: str | None,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    service = runtime.mission_control_service
    record = service.decide_proposal(
        mission_id,
        proposal_id,
        action=GateAction(action),
        comments=comments,
    )
    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_list(
    *,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    records = runtime.mission_control_service.list_missions()
    payload = [_to_payload(record) for record in records]
    if json_output:
        active_out.write(json.dumps(payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0

    if not records:
        active_out.write("no missions found\n")
        return 0

    for record in records:
        mission = record.mission_snapshot
        active_out.write(
            f"{mission.mission_id} phase={mission.phase.value} "
            f"status={mission.status.value} gate={mission.current_gate}\n"
        )
    return 0


def _run_gate_package(
    mission_id: str,
    *,
    gate_name: str,
    markdown_view: str | None,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    gate = GateName(gate_name)
    if markdown_view is not None:
        markdown = (
            invoke_gate_markdown_audit(
                cast(MissionApiService, runtime.mission_control_service),
                mission_id,
                gate,
            )
            if markdown_view == "audit"
            else invoke_gate_markdown(
                cast(MissionApiService, runtime.mission_control_service),
                mission_id,
                gate,
            )
        )
        payload = {
            "gate": gate.value,
            "view": markdown_view,
            "markdown": markdown,
        }
        if json_output:
            active_out.write(json.dumps(payload, ensure_ascii=False, indent=2))
            active_out.write("\n")
            return 0
        active_out.write(str(markdown))
        if not str(markdown).endswith("\n"):
            active_out.write("\n")
        return 0
    packet = runtime.mission_control_service.get_gate_packet(mission_id, gate)
    payload = _to_payload(packet)
    if json_output:
        active_out.write(json.dumps(payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    _write_gate_packet(payload, out=active_out)
    return 0


def _run_show(
    mission_id: str,
    *,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    record = runtime.mission_control_service.get_mission(mission_id)
    payload = _build_mission_payload(runtime, record)
    _write_payload(payload, json_output=json_output, out=active_out)
    return 0


def _run_doctor(
    *,
    mission_id: str | None,
    fail_on_critical: bool,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    service = runtime.mission_control_service
    mission_ids: tuple[str, ...]
    if mission_id is not None:
        mission_ids = (mission_id,)
    else:
        mission_ids = tuple(
            record.mission_snapshot.mission_id
            for record in service.list_missions()
        )
    reports = tuple(
        _to_payload(service.get_runtime_health(current_mission_id))
        for current_mission_id in mission_ids
    )
    runtime_layouts = {
        current_mission_id: _to_payload(service.get_runtime_layout(current_mission_id))
        for current_mission_id in mission_ids
    }
    if json_output:
        if mission_id is not None:
            payload: Any = reports[0] if reports else {}
        else:
            payload = list(reports)
        active_out.write(json.dumps(payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
    else:
        if not reports:
            active_out.write("no missions found\n")
        for report in reports:
            mission_layout = runtime_layouts.get(str(report["mission_id"]), {})
            source_of_truth = mission_layout.get("source_of_truth_keys")
            if isinstance(source_of_truth, list) and source_of_truth:
                truth_summary = ",".join(str(item) for item in source_of_truth)
            else:
                truth_summary = "unknown"
            active_out.write(
                f"{report['mission_id']} severity={report['severity']} "
                f"summary={report['summary']} truth={truth_summary}\n"
            )
    if fail_on_critical and any(report.get("severity") == "critical" for report in reports):
        return 1
    return 0


def _run_inspect(
    mission_id: str,
    *,
    target: str,
    task_id: str | None,
    trace_id: str | None,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    service = runtime.mission_control_service
    payload = _resolve_inspect_payload(
        service=service,
        mission_id=mission_id,
        target=target,
        task_id=task_id,
        trace_id=trace_id,
    )
    normalized = _to_payload(payload)
    if json_output:
        active_out.write(json.dumps(normalized, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    if target == "patch":
        active_out.write(str(normalized["content"]))
        if not str(normalized["content"]).endswith("\n"):
            active_out.write("\n")
        return 0
    if target in {"brainstorm-markdown", "gate-markdown", "gate-markdown-audit"}:
        active_out.write(str(normalized))
        if not str(normalized).endswith("\n"):
            active_out.write("\n")
        return 0
    active_out.write(json.dumps(normalized, ensure_ascii=False, indent=2))
    active_out.write("\n")
    return 0


def _run_patch(
    mission_id: str,
    task_id: str,
    *,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    patch_payload = _to_payload(runtime.mission_control_service.get_patch(mission_id, task_id))
    if json_output:
        active_out.write(json.dumps(patch_payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    active_out.write(str(patch_payload["content"]))
    if not str(patch_payload["content"]).endswith("\n"):
        active_out.write("\n")
    return 0


def _run_workspace(
    mission_id: str,
    task_id: str,
    *,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    workspace_payload = _to_payload(
        runtime.mission_control_service.get_task_workspace(mission_id, task_id)
    )
    if json_output:
        active_out.write(json.dumps(workspace_payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    active_out.write(f"{workspace_payload['workspace_path']}\n")
    return 0


def _run_workspace_recover(
    mission_id: str,
    task_id: str,
    *,
    action: str,
    comments: str | None,
    decided_by: str,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    try:
        recovery_payload = _to_payload(
            invoke_workspace_recovery(
                cast(MissionApiService, runtime.mission_control_service),
                mission_id,
                task_id,
                action=action,
                comments=comments,
                decided_by=decided_by,
            )
        )
    except (
        MissionArtifactError,
        MissionControlError,
        MissionNotFoundError,
        MissionServiceUnavailableError,
    ) as exc:
        raise SystemExit(str(exc)) from exc
    if json_output:
        active_out.write(json.dumps(recovery_payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    active_out.write(json.dumps(recovery_payload, ensure_ascii=False, indent=2))
    active_out.write("\n")
    return 0


def _run_intervene(
    mission_id: str,
    task_id: str,
    *,
    action: str,
    guidance: str | None,
    patch_content: str | None,
    decided_by: str,
    project_root: str,
    state_root: str | None,
    json_output: bool,
    out: TextIO | None = None,
) -> int:
    active_out = out or sys.stdout
    runtime = _build_runtime(project_root=project_root, state_root=state_root)
    try:
        intervention_payload = _to_payload(
            invoke_task_intervention(
                cast(MissionApiService, runtime.mission_control_service),
                mission_id,
                task_id,
                action=action,
                guidance=guidance,
                patch_content=patch_content,
                decided_by=decided_by,
                project_root=runtime.project_root,
            )
        )
    except (
        MissionArtifactError,
        MissionControlError,
        MissionNotFoundError,
        MissionServiceUnavailableError,
    ) as exc:
        raise SystemExit(str(exc)) from exc
    if json_output:
        active_out.write(json.dumps(intervention_payload, ensure_ascii=False, indent=2))
        active_out.write("\n")
        return 0
    active_out.write(json.dumps(intervention_payload, ensure_ascii=False, indent=2))
    active_out.write("\n")
    return 0


def _resolve_inspect_payload(
    *,
    service: MissionControlService,
    mission_id: str,
    target: str,
    task_id: str | None,
    trace_id: str | None,
) -> Any:
    if target == "organization-blueprint":
        return service.get_organization_blueprint()
    if target == "brief":
        return service.get_brief(mission_id)
    if target == "goal-brief":
        return service.get_goal_brief(mission_id)
    if target == "product-document":
        return service.get_product_document(mission_id)
    if target == "architecture-document":
        return service.get_architecture_document(mission_id)
    if target == "product-execution-mapping":
        return service.get_product_execution_mapping(mission_id)
    if target == "cards":
        return service.get_cards(mission_id)
    if target == "brainstorm-markdown":
        return invoke_brainstorm_markdown(cast(MissionApiService, service), mission_id)
    if target == "option-memo":
        return service.get_option_memo(mission_id)
    if target == "acceptance":
        return service.get_acceptance(mission_id)
    if target == "governance":
        return service.get_governance(mission_id)
    if target == "decision-log":
        return service.get_decision_log(mission_id)
    if target == "failure-registry":
        return service.get_failure_registry(mission_id)
    if target == "proposals":
        return service.get_proposals(mission_id)
    if target == "artifacts":
        return service.get_artifact_refs(mission_id)
    if target == "task-tree":
        return service.get_task_tree(mission_id)
    if target == "task-contracts":
        return service.get_task_contracts(mission_id)
    if target == "execution-reports":
        return service.get_execution_reports(mission_id)
    if target == "qa-reports":
        return service.get_qa_reports(mission_id)
    if target == "branch-acceptance-reports":
        return service.get_branch_acceptance_reports(mission_id)
    if target == "module-delivery-bundles":
        return service.get_module_delivery_bundles(mission_id)
    if target == "repository-qa-report":
        return service.get_repository_qa_report(mission_id)
    if target == "task-interventions":
        return service.get_task_interventions(mission_id)
    if target == "upward-review-chain":
        return service.get_upward_review_chain(mission_id)
    if target == "runtime-health":
        return service.get_runtime_health(mission_id)
    if target == "runtime-layout":
        return service.get_runtime_layout(mission_id)
    if target == "workspaces":
        return service.list_task_workspaces(mission_id)
    if target == "timeline":
        return service.get_timeline(mission_id)
    if target == "operations":
        return service.get_operations(mission_id)
    if target == "operations-summary":
        return service.get_operations_summary(mission_id)
    if target == "operations-diagnosis":
        return _read_operations_diagnosis(service, mission_id)
    if target == "operations-traces":
        return service.get_operation_traces(mission_id)
    if target == "operation-trace-tree":
        if trace_id is None:
            raise SystemExit("inspect target 'operation-trace-tree' requires --trace-id")
        return service.get_operation_trace_tree(mission_id, trace_id)
    if target == "gate-markdown":
        record = service.get_mission(mission_id)
        current_gate = record.mission_snapshot.current_gate
        if current_gate is None:
            raise SystemExit(
                "inspect target 'gate-markdown' requires mission to be waiting on a gate"
            )
        return invoke_gate_markdown(
            cast(MissionApiService, service),
            mission_id,
            current_gate,
        )
    if target == "gate-markdown-audit":
        record = service.get_mission(mission_id)
        current_gate = record.mission_snapshot.current_gate
        if current_gate is None:
            raise SystemExit(
                "inspect target 'gate-markdown-audit' requires mission to be waiting on a gate"
            )
        return invoke_gate_markdown_audit(
            cast(MissionApiService, service),
            mission_id,
            current_gate,
        )
    if target == "patch":
        if task_id is None:
            raise SystemExit("inspect target 'patch' requires --task-id")
        return service.get_patch(mission_id, task_id)
    raise SystemExit(f"unsupported inspect target: {target!r}")


def _prompt_for_gate(
    label: str,
    prompt_input: PromptInput,
    *,
    allowed_actions: tuple[GateAction, ...] = tuple(GateAction),
) -> str:
    allowed = "/".join(action.value for action in allowed_actions)
    response = prompt_input(f"{label} action [{allowed}]: ").strip().lower()
    if response not in {action.value for action in allowed_actions}:
        raise SystemExit(f"unsupported {label} action: {response!r}")
    return response


def _build_runtime(
    *,
    project_root: str,
    state_root: str | None,
    executor_command: str | None = None,
    executor_protocol: ExecutorProtocol = "raw_request",
) -> CodeMeshRuntime:
    resolved_project_root, resolved_state_root = _resolve_runtime_roots(
        project_root=project_root,
        state_root=state_root,
    )
    resolved_executor_command = _resolve_executor_command(executor_command)
    return build_runtime(
        project_root=resolved_project_root,
        state_root=resolved_state_root,
        executor_command=resolved_executor_command,
        executor_protocol=executor_protocol,
    )


def _resolve_runtime_roots(
    *,
    project_root: str,
    state_root: str | None,
) -> tuple[str, str]:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_state_root = (
        Path(state_root).expanduser().resolve()
        if state_root is not None
        else resolved_project_root / DEFAULT_STATE_DIRNAME
    )
    return str(resolved_project_root), str(resolved_state_root)


def _resolve_executor_command(executor_command: str | None) -> tuple[str, ...] | None:
    if executor_command is None:
        return None
    parts = tuple(shlex.split(executor_command))
    if not parts:
        raise SystemExit("executor command must not be empty")
    return parts


def _launch_textual_ui(*, runtime: CodeMeshRuntime, mission_id: str) -> int:
    from codemesh.tui import launch_tui_session

    return launch_tui_session(runtime=runtime, mission_id=mission_id)


def _normalize_modules_argument(modules: Sequence[str] | None) -> tuple[str, ...] | None:
    if modules is None:
        return None
    normalized = tuple(dict.fromkeys(item.strip() for item in modules if item.strip()))
    if not normalized:
        raise SystemExit("modules must contain at least one non-empty value")
    return normalized


def _validate_module_selection(
    *,
    module: str | None,
    modules: tuple[str, ...] | None,
) -> None:
    if module is not None and modules is not None:
        raise SystemExit("provide either --module or --modules, not both")


def _build_mission_payload(runtime: CodeMeshRuntime, record: MissionRecord) -> dict[str, Any]:
    service = runtime.mission_control_service
    mission_id = record.mission_snapshot.mission_id
    executor_name: str | None
    executor_protocol: ExecutorProtocol | None
    if runtime.default_executor is None:
        executor_name = "disabled" if runtime.execution_mode == "disabled" else "unconfigured"
        executor_protocol = None
    elif isinstance(runtime.default_executor, CodexCliExecutor):
        executor_name = "external_command"
        executor_protocol = "codemesh_v1"
    elif isinstance(runtime.default_executor, CommandCodexExecutor):
        executor_name = "external_command"
        executor_protocol = "raw_request"
    else:
        executor_name = runtime.default_executor.__class__.__name__
        executor_protocol = None
    payload: dict[str, Any] = {
        "runtime": {
            "project_root": str(runtime.project_root),
            "patch_root": str(runtime.patch_root) if runtime.patch_root is not None else None,
            "state_root": str(runtime.state_root) if runtime.state_root is not None else None,
            "workspace_root": (
                str(runtime.workspace_root)
                if runtime.workspace_root is not None
                else None
            ),
            "executor": executor_name,
            "executor_protocol": executor_protocol,
        },
        "mission": _to_payload(record),
        "brief": _to_payload(service.get_brief(mission_id)),
        "goal_brief": _to_payload(service.get_goal_brief(mission_id)),
        "cards": _to_payload(service.get_cards(mission_id)),
        "option_memo": _to_payload(service.get_option_memo(mission_id)),
        "acceptance": _to_payload(service.get_acceptance(mission_id)),
        "governance": _to_payload(service.get_governance(mission_id)),
        "artifact_refs": _to_payload(service.get_artifact_refs(mission_id)),
    }

    try:
        payload["task_tree"] = _to_payload(service.get_task_tree(mission_id))
        payload["task_contracts"] = _to_payload(service.get_task_contracts(mission_id))
        payload["execution_reports"] = _to_payload(service.get_execution_reports(mission_id))
        payload["qa_reports"] = _to_payload(service.get_qa_reports(mission_id))
        payload["branch_acceptance_reports"] = _to_payload(
            service.get_branch_acceptance_reports(mission_id)
        )
    except MissionArtifactError:
        pass

    if record.mission_snapshot.current_gate is not None:
        payload["gate_package"] = _to_payload(
            service.get_gate_packet(mission_id, record.mission_snapshot.current_gate)
        )

    return payload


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


def _read_operations_diagnosis(
    service: MissionControlService,
    mission_id: str,
) -> dict[str, Any]:
    diagnosis_reader = getattr(service, "get_operations_diagnosis", None)
    if callable(diagnosis_reader):
        diagnosis = _to_payload(diagnosis_reader(mission_id))
        if isinstance(diagnosis, dict):
            return diagnosis
    return _extract_operations_diagnosis(_to_payload(service.get_operations_summary(mission_id)))


def _write_payload(payload: dict[str, Any], *, json_output: bool, out: TextIO) -> None:
    if json_output:
        out.write(json.dumps(payload, ensure_ascii=False, indent=2))
        out.write("\n")
        return

    mission = payload["mission"]["mission_snapshot"]
    acceptance = payload["acceptance"]
    runtime = payload["runtime"]
    out.write(f"project_root: {runtime['project_root']}\n")
    out.write(f"state_root: {runtime['state_root']}\n")
    out.write(f"mission_id: {mission['mission_id']}\n")
    out.write(f"phase: {mission['phase']}\n")
    out.write(f"status: {mission['status']}\n")
    out.write(f"current_gate: {mission['current_gate']}\n")
    out.write(
        "planning_modules: "
        + ",".join(payload["mission"].get("planning_modules", []))
        + "\n"
    )
    out.write(f"accepted: {acceptance['accepted']}\n")
    out.write(f"brief_goal: {payload['brief']['goal']}\n")
    out.write(f"recommended_option: {payload['option_memo']['recommended_option']}\n")
    out.write(f"proposals: {len(payload['governance']['proposals'])}\n")
    if "gate_package" in payload:
        gate_package = payload["gate_package"]
        out.write(f"gate_package: {gate_package['gate']}/{gate_package['status']}\n")
    if "task_tree" in payload:
        out.write(f"task_nodes: {len(payload['task_tree']['nodes'])}\n")
        out.write(f"branch_reports: {len(payload.get('branch_acceptance_reports', []))}\n")


def _write_gate_packet(payload: dict[str, Any], *, out: TextIO) -> None:
    out.write(f"mission_id: {payload['mission_id']}\n")
    out.write(f"gate: {payload['gate']}\n")
    out.write(f"status: {payload['status']}\n")
    out.write(f"phase: {payload['current_phase']}\n")
    out.write(
        "allowed_actions: "
        + ",".join(payload["allowed_actions"])
        + "\n"
    )
    out.write(f"summary: {payload['summary']}\n")


if __name__ == "__main__":
    raise SystemExit(main())
