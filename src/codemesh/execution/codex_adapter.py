from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from pydantic import ValidationError

from codemesh.execution.models import (
    AdapterFailureCategory,
    CodexCliExecutionScope,
    CodexCliRequestEnvelope,
    CodexCliResponseEnvelope,
    ExecutionReport,
    ExecutionRequest,
    ExecutionStatus,
    ExecutorFailureKind,
    ExecutorMode,
    RetryDirective,
)
from codemesh.shared.infra import codex_runtime_environment

DEFAULT_CODEX_BIN = "codex"
DEFAULT_CODEX_MODEL = "gpt-5-codex"
DEFAULT_TEST_COMMAND = (
    "uv",
    "run",
    "--project",
    ".",
    "--extra",
    "dev",
    "python",
    "-m",
    "pytest",
    "--import-mode=importlib",
    "-q",
)
ENV_CODEX_BIN = "CODEMESH_CODEX_BIN"
ENV_CODEX_MODEL = "CODEMESH_CODEX_MODEL"
ENV_CODEX_EXTRA_FLAGS = "CODEMESH_CODEX_EXTRA_FLAGS"
ENV_CODEX_UNSAFE = "CODEMESH_CODEX_UNSAFE"
ENV_SKIP_TESTS = "CODEMESH_EXECUTOR_SKIP_TESTS"
DEFAULT_SUBPROCESS_ENV = {
    "PYTHONDONTWRITEBYTECODE": "1",
}
SANITIZED_SUBPROCESS_ENV_KEYS = (
    "VIRTUAL_ENV",
    "UV_RUN_RECURSION_DEPTH",
    "UV_PROJECT",
    "UV_PROJECT_ENVIRONMENT",
    "PYTHONHOME",
    "PYTHONPATH",
    "__PYVENV_LAUNCHER__",
)
IGNORED_CHANGED_PATH_PARTS = {
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}
IGNORED_CHANGED_PATH_NAMES = {
    ".codemesh-workspace.json",
}
IGNORED_CHANGED_PATH_SUFFIXES = (
    ".codemesh-workspace.finalized.json",
    ".pyc",
    ".pyo",
)


class CodexAdapterError(RuntimeError):
    pass


@dataclass(frozen=True)
class _CodexRunResult:
    returncode: int
    stdout: str
    stderr: str
    last_message: str


@dataclass(frozen=True)
class _TestRunResult:
    passed: bool
    command: str
    detail: str


def parse_execution_envelope(payload: Mapping[str, object]) -> CodexCliRequestEnvelope:
    try:
        return CodexCliRequestEnvelope.model_validate(payload)
    except ValidationError:
        request = ExecutionRequest.model_validate(payload)
        return CodexCliRequestEnvelope(
            request=request,
            scope=CodexCliExecutionScope(
                owned_paths=request.contract.filesystem_scope.owned_paths,
                readable_paths=request.contract.filesystem_scope.readable_paths,
                forbidden_paths=request.contract.filesystem_scope.forbidden_paths,
                docs=request.contract.docs,
                tests=request.contract.tests,
                inputs=request.contract.inputs,
                outputs=request.contract.outputs,
            ),
        )


def build_codex_prompt(envelope: CodexCliRequestEnvelope) -> str:
    request = envelope.request
    contract = request.contract
    scope = envelope.scope
    mode_guidance = (
        "- Treat this as a verification pass. Source implementation is read-only unless "
        "the contract explicitly owns it.\n"
        "- Prefer proving the approved slice with tests and documentation evidence over "
        "introducing new implementation structure.\n"
        "- Finish as soon as the declared tests/docs prove the approved slice; do not "
        "re-open product or architecture decisions.\n\n"
        if request.mode == ExecutorMode.VERIFY
        else ""
    )
    acceptance = "\n".join(f"- {item}" for item in contract.acceptance) or "- (none)"
    tests = "\n".join(f"- {item}" for item in contract.tests) or "- (none)"
    docs = "\n".join(f"- {item}" for item in contract.docs) or "- (none)"
    inputs = "\n".join(f"- {item}" for item in contract.inputs) or "- (none)"
    outputs = "\n".join(f"- {item}" for item in contract.outputs) or "- (none)"
    dependency_task_ids = (
        "\n".join(f"- {item}" for item in contract.context_contract.dependency_task_ids)
        or "- (none)"
    )
    approved_artifact_refs = (
        "\n".join(f"- {item}" for item in contract.context_contract.approved_artifact_refs)
        or "- (none)"
    )
    owned = "\n".join(f"- {item}" for item in scope.owned_paths) or "- (none)"
    readable = "\n".join(f"- {item}" for item in scope.readable_paths) or "- (none)"
    forbidden = "\n".join(f"- {item}" for item in scope.forbidden_paths) or "- (none)"
    external_imports = (
        "\n".join(f"- {item}" for item in contract.import_policy.allowed_external_imports)
        or "- (none)"
    )
    forbidden_imports = (
        "\n".join(f"- {item}" for item in contract.import_policy.forbidden_cross_module_imports)
        or "- (none)"
    )

    return (
        "You are CodeMesh execution worker. Complete exactly one task contract.\n\n"
        "Priority order:\n"
        "1. Follow filesystem scope strictly.\n"
        "2. Implement the task goal with minimal, auditable edits.\n"
        "3. Prepare the workspace so declared tests can pass in CodeMesh verification.\n"
        "4. Update declared docs (including PROCESS.md).\n\n"
        f"Task ID: {request.task_id}\n"
        f"Mode: {request.mode.value}\n"
        f"Title: {contract.title}\n"
        f"Goal: {contract.goal}\n"
        f"Scope Description: {contract.scope_description}\n"
        f"Module: {contract.module}\n\n"
        "Inputs:\n"
        f"{inputs}\n\n"
        "Structured Context Contract:\n"
        "Dependency task ids:\n"
        f"{dependency_task_ids}\n\n"
        "Approved artifact refs:\n"
        f"{approved_artifact_refs}\n\n"
        "- peer chat context is forbidden\n\n"
        "Expected Outputs:\n"
        f"{outputs}\n\n"
        "Acceptance Criteria:\n"
        f"{acceptance}\n\n"
        "Declared Tests:\n"
        f"{tests}\n\n"
        "Declared Docs:\n"
        f"{docs}\n\n"
        "Filesystem Scope:\n"
        "Owned paths (writable):\n"
        f"{owned}\n\n"
        "Readable paths (read-only):\n"
        f"{readable}\n\n"
        "Forbidden paths (must not touch):\n"
        f"{forbidden}\n\n"
        "Import Policy:\n"
        "Allowed external imports:\n"
        f"{external_imports}\n\n"
        "Forbidden cross-module imports:\n"
        f"{forbidden_imports}\n\n"
        "Execution protocol:\n"
        f"- cycle: {contract.execution_protocol.cycle}\n"
        f"- process_doc_path: {contract.execution_protocol.process_doc_path}\n"
        f"- module_readme_required: {contract.execution_protocol.module_readme_required}\n"
        "- update SDK/API docs on external API changes when requested by the task contract\n\n"
        "Verification rules:\n"
        "- Do not execute the declared test commands yourself.\n"
        "- Inspect tests as needed, but leave actual test execution to "
        "CodeMesh isolated verification.\n"
        f"{mode_guidance}"
        "- Preserve existing tested semantics unless the contract explicitly "
        "changes them.\n"
        "- Refine the local implementation in place; do not replace it with a "
        "parallel abstraction, store layer, or report shape.\n"
        "- If satisfying the contract would require edits outside owned/docs "
        "scope, stop and report the blocker instead of widening scope.\n\n"
        "Final response format:\n"
        "- One short summary paragraph\n"
        "- `Changed Files:` bullet list\n"
        "- `Tests:` bullet list with pass/fail\n"
        "- `Docs Updated:` bullet list\n"
        "- `Unresolved Risks:` bullet list (or `none`)\n"
    )


def collect_changed_paths(
    *,
    codebase_root: Path,
    tracked_rules: tuple[str, ...],
    before_snapshot: dict[str, str],
) -> tuple[str, ...]:
    from_git = _collect_changed_paths_from_git(codebase_root)
    if from_git is not None:
        return tuple(path for path in from_git if not _is_ignored_changed_path(path))

    after_snapshot = _snapshot_rules(codebase_root, tracked_rules)
    changed: set[str] = set(before_snapshot) | set(after_snapshot)
    return tuple(
        sorted(
            path
            for path in changed
            if before_snapshot.get(path) != after_snapshot.get(path)
            and not _is_ignored_changed_path(path)
        )
    )


def classify_changed_paths(
    *,
    changed_paths: tuple[str, ...],
    envelope: CodexCliRequestEnvelope,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    request = envelope.request
    owned_rules = request.contract.filesystem_scope.owned_paths
    doc_rules = request.contract.docs
    allowed_rules = (*owned_rules, *doc_rules)

    changed_files = tuple(path for path in changed_paths if _matches_any(path, owned_rules))
    docs_updated = tuple(path for path in changed_paths if _matches_any(path, doc_rules))
    violations = tuple(path for path in changed_paths if not _matches_any(path, allowed_rules))
    return changed_files, docs_updated, violations


def run_codex_adapter(
    *,
    envelope: CodexCliRequestEnvelope,
    environment: Mapping[str, str],
) -> ExecutionReport:
    request = envelope.request
    codebase_root = Path(request.codebase_root).expanduser().resolve()
    tracked_rules = _collect_tracked_rules(envelope)
    before_snapshot = _snapshot_rules(codebase_root, tracked_rules)

    try:
        codex_result = _invoke_codex(envelope, environment=environment)
    except (CodexAdapterError, OSError) as exc:
        return _blocked_report(
            envelope,
            reason=str(exc),
            failure_kind=ExecutorFailureKind.COMMAND_START_FAILED,
            failure_category=AdapterFailureCategory.START_FAILED,
        )

    if codex_result.returncode != 0:
        message = _compact_text(codex_result.stderr) or _compact_text(codex_result.stdout)
        if not message:
            message = f"codex exec failed with exit code {codex_result.returncode}"
        return _blocked_report(
            envelope,
            reason=message,
            failure_kind=ExecutorFailureKind.COMMAND_EXIT_NONZERO,
            failure_category=AdapterFailureCategory.EXIT_NONZERO,
        )

    changed_paths = collect_changed_paths(
        codebase_root=codebase_root,
        tracked_rules=tracked_rules,
        before_snapshot=before_snapshot,
    )
    changed_files, docs_updated, scope_violations = classify_changed_paths(
        changed_paths=changed_paths,
        envelope=envelope,
    )
    if scope_violations:
        violation_preview = ", ".join(scope_violations[:5])
        return _blocked_report(
            envelope,
            reason=(
                "codex modified files outside owned/docs scope: "
                f"{violation_preview}"
            ),
            failure_kind=ExecutorFailureKind.INVALID_REPORT_PAYLOAD,
            failure_category=AdapterFailureCategory.PROTOCOL,
        )

    if not changed_files and not docs_updated:
        summary = _build_summary(request.task_id, codex_result.last_message)
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.FAILED,
            summary=f"{summary}; no delivery evidence was written",
            changed_files=(),
            tests_run=request.contract.tests,
            decisions=(
                "executed via codex exec",
                f"changed paths detected: {len(changed_paths)}",
                "execution produced no changed files or declared docs",
            ),
            docs_updated=(),
            unresolved_risks=(
                "codex returned without updating owned paths or declared docs",
            ),
            retry_directive=RetryDirective.RETRY,
            blocked_reason=None,
        )

    test_outcomes = _run_declared_tests(envelope, environment=environment)
    test_details = tuple(result.detail for result in test_outcomes)
    test_passed = all(result.passed for result in test_outcomes)
    summary = _build_summary(request.task_id, codex_result.last_message)

    decisions = (
        "executed via codex exec",
        f"changed paths detected: {len(changed_paths)}",
        *test_details,
    )
    if test_passed:
        return ExecutionReport(
            task_id=request.task_id,
            mode=request.mode,
            status=ExecutionStatus.SUCCEEDED,
            summary=summary,
            changed_files=changed_files,
            tests_run=request.contract.tests,
            decisions=decisions,
            docs_updated=docs_updated,
            unresolved_risks=(),
        )

    return ExecutionReport(
        task_id=request.task_id,
        mode=request.mode,
        status=ExecutionStatus.FAILED,
        summary=f"{summary}; declared tests failed",
        changed_files=changed_files,
        tests_run=request.contract.tests,
        decisions=decisions,
        docs_updated=docs_updated,
        unresolved_risks=(
            "one or more declared test targets failed in codex adapter verification",
        ),
        retry_directive=RetryDirective.RETRY,
        blocked_reason=None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CodeMesh Codex adapter executor")
    parser.add_argument(
        "--print-prompt",
        action="store_true",
        help="Print generated prompt for debugging and exit.",
    )
    args = parser.parse_args(argv)
    payload_text = sys.stdin.read()
    if not payload_text.strip():
        _write_stdout_json(_error_envelope("empty stdin payload"))
        return 0

    try:
        payload_obj = json.loads(payload_text)
        if not isinstance(payload_obj, dict):
            raise CodexAdapterError("stdin payload must be a JSON object")
        envelope = parse_execution_envelope(payload_obj)
        if args.print_prompt:
            sys.stdout.write(build_codex_prompt(envelope))
            sys.stdout.write("\n")
            return 0
        report = run_codex_adapter(envelope=envelope, environment=os.environ)
        _write_stdout_json(CodexCliResponseEnvelope(report=report).model_dump(mode="json"))
        return 0
    except (json.JSONDecodeError, ValidationError, CodexAdapterError) as exc:
        _write_stdout_json(_error_envelope(str(exc)))
        return 0


def _invoke_codex(
    envelope: CodexCliRequestEnvelope,
    *,
    environment: Mapping[str, str],
) -> _CodexRunResult:
    request = envelope.request
    codebase_root = Path(request.codebase_root).expanduser().resolve()
    if not codebase_root.exists():
        raise CodexAdapterError(f"codebase_root does not exist: {codebase_root}")

    codex_bin = environment.get(ENV_CODEX_BIN, DEFAULT_CODEX_BIN)
    model = _resolve_codex_model(environment)
    extra_flags = environment.get(ENV_CODEX_EXTRA_FLAGS, "").strip()
    unsafe_mode = environment.get(ENV_CODEX_UNSAFE, "").strip() == "1"

    with NamedTemporaryFile(delete=False, suffix=".txt") as temp_file:
        message_path = Path(temp_file.name)

    command: list[str] = [
        codex_bin,
        "exec",
        "--skip-git-repo-check",
        "--color",
        "never",
        "--ephemeral",
        "--output-last-message",
        str(message_path),
        "-C",
        str(codebase_root),
    ]
    command.extend(["--model", model])
    if unsafe_mode:
        command.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        command.extend(["--full-auto", "--sandbox", "workspace-write"])
    if extra_flags:
        command.extend(shlex.split(extra_flags))
    command.append("-")

    prompt = build_codex_prompt(envelope)
    with codex_runtime_environment(environment) as runtime:
        completed = subprocess.run(
            command,
            input=prompt,
            text=True,
            capture_output=True,
            cwd=codebase_root,
            env=_build_subprocess_env(runtime.env),
            check=False,
        )
    last_message = ""
    try:
        last_message = message_path.read_text(encoding="utf-8")
    except OSError:
        last_message = ""
    try:
        message_path.unlink()
    except OSError:
        pass

    return _CodexRunResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        last_message=last_message,
    )


def _run_declared_tests(
    envelope: CodexCliRequestEnvelope,
    *,
    environment: Mapping[str, str],
) -> tuple[_TestRunResult, ...]:
    if environment.get(ENV_SKIP_TESTS, "").strip() == "1":
        return (
            _TestRunResult(
                passed=True,
                command="skip",
                detail="tests skipped by CODEMESH_EXECUTOR_SKIP_TESTS=1",
            ),
        )

    codebase_root = Path(envelope.request.codebase_root).expanduser().resolve()
    outcomes: list[_TestRunResult] = []
    with TemporaryDirectory(prefix="codemesh-test-workspace-") as temp_dir:
        snapshot_root = Path(temp_dir) / codebase_root.name
        _snapshot_test_workspace(codebase_root, snapshot_root)
        _purge_test_runtime_artifacts(snapshot_root)
        test_env = _build_test_subprocess_env(environment, codebase_root=snapshot_root)
        for target in envelope.request.contract.tests:
            command = _resolve_test_command(target, codebase_root=snapshot_root)
            completed = subprocess.run(
                command,
                text=True,
                capture_output=True,
                cwd=snapshot_root,
                env=test_env,
                check=False,
            )
            command_text = " ".join(command)
            if completed.returncode == 0:
                outcomes.append(
                    _TestRunResult(
                        passed=True,
                        command=command_text,
                        detail=f"test pass: {command_text}",
                    )
                )
                continue
            stderr = _compact_text(completed.stderr)
            stdout = _compact_text(completed.stdout)
            detail_text = stderr or stdout or f"exit={completed.returncode}"
            outcomes.append(
                _TestRunResult(
                    passed=False,
                    command=command_text,
                    detail=f"test fail: {command_text} -> {detail_text}",
                )
            )
    return tuple(outcomes)


def _resolve_codex_model(environment: Mapping[str, str]) -> str:
    configured = environment.get(ENV_CODEX_MODEL, "").strip()
    if configured:
        return configured
    return DEFAULT_CODEX_MODEL


def _resolve_test_command(target: str, *, codebase_root: Path) -> tuple[str, ...]:
    normalized = target.strip()
    if normalized and " " not in normalized and _looks_like_repo_test_target(normalized):
        return (*DEFAULT_TEST_COMMAND, normalized)
    if normalized:
        return tuple(shlex.split(normalized))
    return DEFAULT_TEST_COMMAND


def _collect_changed_paths_from_git(codebase_root: Path) -> tuple[str, ...] | None:
    diff = _run_git_list_command(codebase_root, ("diff", "--name-only"))
    if diff is None:
        return None
    cached = _run_git_list_command(codebase_root, ("diff", "--cached", "--name-only")) or ()
    untracked = _run_git_list_command(
        codebase_root,
        ("ls-files", "--others", "--exclude-standard"),
    ) or ()
    combined = tuple(sorted(dict.fromkeys((*diff, *cached, *untracked))))
    return combined


def _run_git_list_command(
    codebase_root: Path,
    git_args: tuple[str, ...],
) -> tuple[str, ...] | None:
    completed = subprocess.run(
        ("git", *git_args),
        cwd=codebase_root,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return None
    lines = tuple(
        line.strip()
        for line in completed.stdout.splitlines()
        if line.strip()
    )
    return lines


def _build_subprocess_env(environment: Mapping[str, str]) -> dict[str, str]:
    merged = dict(os.environ)
    merged.update(environment)
    for key in SANITIZED_SUBPROCESS_ENV_KEYS:
        merged.pop(key, None)
    for key, value in DEFAULT_SUBPROCESS_ENV.items():
        merged.setdefault(key, value)
    return merged


def _build_test_subprocess_env(
    environment: Mapping[str, str],
    *,
    codebase_root: Path,
) -> dict[str, str]:
    merged = _build_subprocess_env(environment)
    src_root = codebase_root / "src"
    if src_root.exists():
        merged["PYTHONPATH"] = src_root.as_posix()
    merged["UV_CACHE_DIR"] = (codebase_root / ".uv-cache").as_posix()
    merged["UV_PROJECT_ENVIRONMENT"] = ".venv"
    return merged


def _collect_tracked_rules(envelope: CodexCliRequestEnvelope) -> tuple[str, ...]:
    contract = envelope.request.contract
    return tuple(
        dict.fromkeys(
            (
                *contract.filesystem_scope.owned_paths,
                *contract.filesystem_scope.readable_paths,
                *contract.filesystem_scope.forbidden_paths,
                *contract.docs,
            )
        )
    )


def _snapshot_rules(codebase_root: Path, rules: tuple[str, ...]) -> dict[str, str]:
    snapshots: dict[str, str] = {}
    for rule in rules:
        normalized = _normalize_rule(rule)
        target = codebase_root / normalized
        if target.is_file():
            snapshots[normalized] = _hash_file(target)
            continue
        if not target.exists() or not target.is_dir():
            continue
        for file_path in target.rglob("*"):
            if not file_path.is_file():
                continue
            relative = file_path.relative_to(codebase_root).as_posix()
            snapshots[relative] = _hash_file(file_path)
    return snapshots


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _matches_any(path: str, rules: tuple[str, ...]) -> bool:
    return any(_path_matches_rule(path, rule) for rule in rules)


def _path_matches_rule(path: str, rule: str) -> bool:
    normalized_path = _normalize_rule(path)
    normalized_rule = _normalize_rule(rule)
    if normalized_rule.endswith("/"):
        return normalized_path.startswith(normalized_rule)
    return normalized_path == normalized_rule


def _normalize_rule(value: str) -> str:
    normalized = value.strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized == ".":
        return ""
    return normalized


def _looks_like_repo_test_target(value: str) -> bool:
    normalized = _normalize_rule(value)
    if not normalized:
        return False
    return (
        normalized.startswith("tests/")
        or normalized.endswith(".py")
        or normalized.endswith("/")
        or "/" in normalized
    )


def _is_ignored_changed_path(path: str) -> bool:
    normalized = _normalize_rule(path)
    path_obj = Path(normalized)
    if path_obj.name in IGNORED_CHANGED_PATH_NAMES:
        return True
    if any(path_obj.name.endswith(suffix) for suffix in IGNORED_CHANGED_PATH_SUFFIXES):
        return True
    return any(part in IGNORED_CHANGED_PATH_PARTS for part in path_obj.parts)


def _snapshot_test_workspace(source_root: Path, target_root: Path) -> None:
    shutil.copytree(
        source_root,
        target_root,
        ignore=shutil.ignore_patterns(
            ".git",
        ),
    )


def _purge_test_runtime_artifacts(workspace_root: Path) -> None:
    for name in (".venv", ".pytest_cache", ".ruff_cache", ".mypy_cache"):
        candidate = workspace_root / name
        if not candidate.exists():
            continue
        if candidate.is_dir():
            shutil.rmtree(candidate)
            continue
        candidate.unlink()


def _build_summary(task_id: str, last_message: str) -> str:
    for line in last_message.splitlines():
        text = line.strip()
        if text:
            return f"codex completed {task_id}: {_truncate(text, 160)}"
    return f"codex completed {task_id}"


def _blocked_report(
    envelope: CodexCliRequestEnvelope,
    *,
    reason: str,
    failure_kind: ExecutorFailureKind,
    failure_category: AdapterFailureCategory,
) -> ExecutionReport:
    request = envelope.request
    return ExecutionReport(
        task_id=request.task_id,
        mode=request.mode,
        status=ExecutionStatus.BLOCKED,
        summary=f"codex adapter blocked {request.task_id}",
        tests_run=request.contract.tests,
        decisions=(
            "codex adapter blocked execution",
            f"failure_category={failure_category.value}",
            f"failure_kind={failure_kind.value}",
        ),
        retry_directive=RetryDirective.ESCALATE,
        blocked_reason=reason,
        adapter_failure_category=failure_category,
        executor_failure_kind=failure_kind,
    )


def _error_envelope(reason: str) -> dict[str, object]:
    report = ExecutionReport(
        task_id="unknown",
        mode=ExecutorMode.BUILD,
        status=ExecutionStatus.BLOCKED,
        summary="codex adapter could not parse request payload",
        retry_directive=RetryDirective.ESCALATE,
        blocked_reason=reason,
        adapter_failure_category=AdapterFailureCategory.PROTOCOL,
        executor_failure_kind=ExecutorFailureKind.INVALID_JSON,
    )
    return CodexCliResponseEnvelope(report=report).model_dump(mode="json")


def _write_stdout_json(payload: Mapping[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    sys.stdout.write("\n")


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def _compact_text(text: str) -> str:
    return _truncate(" ".join(text.split()), 220)


if __name__ == "__main__":
    raise SystemExit(main())
