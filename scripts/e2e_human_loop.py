#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run a real end-to-end CodeMesh mission with codex executor and "
            "human-in-loop gate decisions."
        )
    )
    parser.add_argument(
        "--requirement",
        required=True,
        help="Raw requirement text for mission creation.",
    )
    parser.add_argument(
        "--project-root",
        required=True,
        help="Target project directory that CodeMesh should modify.",
    )
    parser.add_argument(
        "--state-root",
        default=None,
        help="Optional state directory. Defaults to <project_root>/.codemesh.",
    )
    parser.add_argument(
        "--modules",
        nargs="+",
        default=("app",),
        help="Preferred planning modules passed to mission creation.",
    )
    parser.add_argument(
        "--executor-command",
        default="uv run python -m codemesh.execution.codex_adapter",
        help="External executor command passed to CodeMesh gate operations.",
    )
    parser.add_argument(
        "--executor-protocol",
        default="codemesh_v1",
        choices=("raw_request", "codemesh_v1"),
        help="Executor protocol for --executor-command.",
    )
    parser.add_argument(
        "--no-bootstrap",
        action="store_true",
        help="Disable initial target-project scaffold creation.",
    )
    args = parser.parse_args(argv)

    project_root = Path(args.project_root).expanduser().resolve()
    state_root = (
        Path(args.state_root).expanduser().resolve()
        if args.state_root is not None
        else project_root / ".codemesh"
    )

    if not args.no_bootstrap:
        _bootstrap_target_project(project_root)

    create_payload = _run_mission_json(
        "create",
        args.requirement,
        project_root=project_root,
        state_root=state_root,
        modules=tuple(args.modules),
    )
    mission_id = str(create_payload["mission"]["mission_snapshot"]["mission_id"])
    print(f"\n[CodeMesh] mission created: {mission_id}")
    print(f"[CodeMesh] project_root: {project_root}")
    print(f"[CodeMesh] state_root: {state_root}\n")

    while True:
        snapshot_payload = _run_mission_json(
            "show",
            mission_id,
            project_root=project_root,
            state_root=state_root,
        )
        mission = snapshot_payload["mission"]["mission_snapshot"]
        phase = str(mission["phase"])
        status = str(mission["status"])
        current_gate = mission["current_gate"]

        print(f"[Status] phase={phase} status={status} gate={current_gate}")
        if status in {"completed", "rejected"}:
            break

        if current_gate == "gate_a" or current_gate == "gate_b":
            _print_gate_packet(
                mission_id=mission_id,
                gate_name=str(current_gate),
                project_root=project_root,
                state_root=state_root,
            )
            action, comments = _prompt_gate_action(gate_name=str(current_gate))
            _run_mission_json(
                "gate",
                mission_id,
                str(current_gate),
                action,
                *(
                    ("--comments", comments)
                    if comments is not None
                    else ()
                ),
                project_root=project_root,
                state_root=state_root,
                executor_command=args.executor_command,
                executor_protocol=args.executor_protocol,
            )
            continue

        if current_gate == "gate_c":
            proposals = _run_mission_json(
                "inspect",
                mission_id,
                "proposals",
                project_root=project_root,
                state_root=state_root,
            )
            pending = [item for item in proposals if item.get("status") == "pending"]
            if not pending:
                print("[Gate C] no pending proposals, continue...\n")
                break
            for proposal in pending:
                proposal_id = str(proposal["proposal_id"])
                proposal_type = str(proposal["proposal_type"])
                recommendation = str(proposal["recommendation"])
                print(f"\n[Gate C] proposal={proposal_id} type={proposal_type}")
                print(f"recommendation: {recommendation}")
                action, comments = _prompt_gate_c_action()
                _run_mission_json(
                    "proposal",
                    mission_id,
                    proposal_id,
                    action,
                    *(
                        ("--comments", comments)
                        if comments is not None
                        else ()
                    ),
                    project_root=project_root,
                    state_root=state_root,
                )
            continue

        # Gate not pending: continue polling to next phase.
        if status == "active":
            print("[CodeMesh] mission active without gate pause, continue...\n")
            continue
        break

    _print_final_summary(mission_id=mission_id, project_root=project_root, state_root=state_root)
    return 0


def _bootstrap_target_project(project_root: Path) -> None:
    project_root.mkdir(parents=True, exist_ok=True)
    (project_root / "src/codemesh/shared").mkdir(parents=True, exist_ok=True)
    (project_root / "tests").mkdir(parents=True, exist_ok=True)
    _write_if_absent(
        project_root / "README.md",
        "# CodeMesh Target Project\n\nManaged by CodeMesh end-to-end demo script.\n",
    )
    _write_if_absent(project_root / "src/codemesh/__init__.py", "__all__ = ()\n")
    _write_if_absent(project_root / "src/codemesh/shared/__init__.py", "__all__ = ()\n")
    _write_if_absent(
        project_root / "pyproject.toml",
        (
            "[project]\n"
            "name = \"codemesh-target\"\n"
            "version = \"0.1.0\"\n"
            "requires-python = \">=3.11\"\n"
        ),
    )
    _ensure_git_repository(project_root)


def _ensure_git_repository(project_root: Path) -> None:
    if (project_root / ".git").exists():
        return
    subprocess.run(
        ("git", "init"),
        cwd=project_root,
        text=True,
        capture_output=True,
        check=False,
    )


def _write_if_absent(path: Path, content: str) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _run_mission_json(
    command: str,
    *positionals: str,
    project_root: Path,
    state_root: Path,
    modules: tuple[str, ...] | None = None,
    executor_command: str | None = None,
    executor_protocol: str | None = None,
) -> Any:
    cmd = [
        "uv",
        "run",
        "codemesh",
        "mission",
        command,
        *positionals,
        "--project-root",
        str(project_root),
        "--state-root",
        str(state_root),
    ]
    if modules:
        cmd.extend(["--modules", *modules])
    if executor_command is not None:
        cmd.extend(["--executor-command", executor_command])
    if executor_protocol is not None:
        cmd.extend(["--executor-protocol", executor_protocol])
    cmd.append("--json")

    completed = subprocess.run(
        cmd,
        cwd=Path(__file__).resolve().parents[1],
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "command failed: "
            + " ".join(cmd)
            + "\nstdout:\n"
            + completed.stdout
            + "\nstderr:\n"
            + completed.stderr
        )
    return json.loads(completed.stdout)


def _print_gate_packet(
    *,
    mission_id: str,
    gate_name: str,
    project_root: Path,
    state_root: Path,
) -> None:
    packet = _run_mission_json(
        "gate-package",
        mission_id,
        gate_name,
        project_root=project_root,
        state_root=state_root,
    )
    print(f"\n[{gate_name}] summary: {packet['summary']}")
    print(f"[{gate_name}] allowed_actions: {', '.join(packet['allowed_actions'])}")

    review_package = packet.get("review_package")
    if not isinstance(review_package, dict):
        return
    if gate_name == "gate_a":
        option = review_package.get("option_memo", {})
        recommended = option.get("recommended_option")
        modules = option.get("modules", [])
        if recommended is not None:
            print(f"[{gate_name}] recommended_option: {recommended}")
        if isinstance(modules, list) and modules:
            print(f"[{gate_name}] modules: {', '.join(str(item) for item in modules)}")
        return

    if gate_name == "gate_b":
        checklist = review_package.get("gate_b_checklist", {})
        coverage = checklist.get("requirement_coverage", [])
        risks = checklist.get("risk_assessment", [])
        print(f"[{gate_name}] requirement_coverage_items: {len(coverage)}")
        print(f"[{gate_name}] risk_items: {len(risks)}")
        return


def _prompt_gate_action(*, gate_name: str) -> tuple[str, str | None]:
    allowed = ("approve", "revise", "reject")
    while True:
        action = input(f"{gate_name} action [{'/'.join(allowed)}]: ").strip().lower()
        if action not in allowed:
            print(f"unsupported action: {action}")
            continue
        comments: str | None = None
        if action in {"revise", "reject"}:
            comments = input(f"{gate_name} comments: ").strip()
            if action == "revise" and not comments:
                print("revise requires comments.")
                continue
        return action, comments


def _prompt_gate_c_action() -> tuple[str, str | None]:
    allowed = ("approve", "reject")
    while True:
        action = input(f"gate_c action [{'/'.join(allowed)}]: ").strip().lower()
        if action not in allowed:
            print(f"unsupported action: {action}")
            continue
        comments: str | None = None
        if action == "reject":
            comments = input("gate_c reject comments (optional): ").strip() or None
        return action, comments


def _print_final_summary(*, mission_id: str, project_root: Path, state_root: Path) -> None:
    payload = _run_mission_json(
        "show",
        mission_id,
        project_root=project_root,
        state_root=state_root,
    )
    mission = payload["mission"]["mission_snapshot"]
    print("\n===== Final Mission Snapshot =====")
    print(f"mission_id: {mission['mission_id']}")
    print(f"phase: {mission['phase']}")
    print(f"status: {mission['status']}")
    print(f"current_gate: {mission['current_gate']}")

    reports = payload.get("execution_reports", [])
    docs_updated: list[str] = []
    for report in reports:
        docs_updated.extend(report.get("docs_updated", []))
    if docs_updated:
        unique_docs = sorted(dict.fromkeys(docs_updated))
        print("\nGenerated/updated docs:")
        for path in unique_docs:
            print(f"- {path}")

    runtime_layout = _run_mission_json(
        "inspect",
        mission_id,
        "runtime-layout",
        project_root=project_root,
        state_root=state_root,
    )
    print("\nRuntime layout source of truth:")
    for key in runtime_layout.get("source_of_truth_keys", []):
        print(f"- {key}")
    print("\nNext commands:")
    print(
        "  uv run codemesh start \"<new requirement>\" "
        f"--project-root {project_root} --state-root {state_root} "
        "--executor-command \"uv run python -m codemesh.execution.codex_adapter\" "
        "--executor-protocol codemesh_v1"
    )
    print(
        f"  uv run codemesh resume {mission_id} "
        f"--project-root {project_root} --state-root {state_root} "
        "--executor-command \"uv run python -m codemesh.execution.codex_adapter\" "
        "--executor-protocol codemesh_v1"
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\ninterrupted")
        raise SystemExit(130) from None
    except Exception as exc:  # noqa: BLE001
        print(f"\nerror: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
