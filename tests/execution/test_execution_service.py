from __future__ import annotations

import json
import sys

import pytest
from pydantic import ValidationError

from codemesh.execution import (
    CodexCliExecutor,
    CommandCodexExecutor,
    ExecutionRequest,
    ExecutionService,
    ExecutionStatus,
    ExecutorFailureKind,
    ExecutorMode,
    RetryDirective,
    StubExecutor,
    build_execution_request,
)
from codemesh.planning import (
    ExecutionProtocol,
    FilesystemScope,
    ImportPolicy,
    TaskContract,
    Traceability,
)


def build_contract(task_id: str = "T-1") -> TaskContract:
    return TaskContract(
        task_id=task_id,
        title="bootstrap skeleton",
        goal="create package skeleton",
        module="app",
        scope_description=(
            "Create the app package skeleton and keep execution concerns "
            "out of this task."
        ),
        tests=("tests/app/test_bootstrap.py",),
        docs=("src/codemesh/app/PROCESS.md", "src/codemesh/app/README.md"),
        acceptance=("tests pass",),
        filesystem_scope=FilesystemScope(
            owned_paths=("src/codemesh/app/",),
            readable_paths=("src/codemesh/shared/",),
        ),
        import_policy=ImportPolicy(),
        traceability=Traceability(
            option_memo_ref="option_memo_v1.md",
            architecture_module="app",
            acceptance_criteria_refs=("criterion_1",),
            decision_rationale="bootstrap first",
        ),
        execution_protocol=ExecutionProtocol(process_doc_path="src/codemesh/app/PROCESS.md"),
    )


def test_stub_executor_returns_success_report() -> None:
    request = build_execution_request(build_contract(), mode=ExecutorMode.BUILD)

    report = ExecutionService().run(
        StubExecutor(docs_updated=("src/codemesh/app/PROCESS.md",)),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.changed_files == ("src/codemesh/app/",)
    assert report.docs_updated == ("src/codemesh/app/PROCESS.md",)


def test_stub_executor_can_return_blocked_report() -> None:
    request = build_execution_request(build_contract(), mode=ExecutorMode.VERIFY)

    report = ExecutionService().run(
        StubExecutor(
            forced_status=ExecutionStatus.BLOCKED,
            retry_directive=RetryDirective.ESCALATE,
            blocked_reason="manual decision required",
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.ESCALATE
    assert report.blocked_reason == "manual decision required"


def test_request_rejects_task_id_mismatch() -> None:
    with pytest.raises(ValidationError):
        ExecutionRequest(
            task_id="T-1",
            contract=build_contract(task_id="T-2"),
            mode=ExecutorMode.BUILD,
        )


def test_execution_report_carries_unresolved_risks() -> None:
    request = build_execution_request(build_contract(), mode=ExecutorMode.REVIEW)

    report = ExecutionService().run(
        StubExecutor(
            unresolved_risks=("naming collision still possible in downstream tests",),
        ),
        request,
    )

    assert report.unresolved_risks == ("naming collision still possible in downstream tests",)


def test_build_execution_request_carries_explicit_codebase_root(tmp_path) -> None:
    request = build_execution_request(
        build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=tmp_path / "workspace",
    )

    assert request.codebase_root == str(tmp_path / "workspace")


def test_command_executor_reads_report_from_stdout(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (
                sys.executable,
                "-c",
                (
                    "import json, sys; "
                    "payload=json.load(sys.stdin); "
                    "json.dump({"
                    "'task_id': payload['task_id'], "
                    "'mode': payload['mode'], "
                    "'status': 'succeeded', "
                    "'summary': 'external executor completed task', "
                    "'changed_files': ['src/codemesh/app/__init__.py'], "
                    "'tests_run': payload['contract']['tests'], "
                    "'decisions': ['used external command executor'], "
                    "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
                    "'unresolved_risks': []"
                    "}, sys.stdout)"
                ),
            )
        ),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.task_id == "T-1"
    assert report.docs_updated == ("src/codemesh/app/PROCESS.md",)


def test_command_executor_returns_blocked_report_on_nonzero_exit(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (
                sys.executable,
                "-c",
                "import sys; sys.stderr.write('executor boom'); raise SystemExit(3)",
            )
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.ESCALATE
    assert report.blocked_reason == "executor boom"
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_EXIT_NONZERO


def test_command_executor_returns_blocked_report_on_start_failure(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(("__codemesh_missing_command__",)),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_START_FAILED


def test_command_executor_returns_blocked_report_on_empty_stdout(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor((sys.executable, "-c", "pass")),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.blocked_reason == "command executor returned empty stdout"
    assert report.executor_failure_kind == ExecutorFailureKind.EMPTY_STDOUT


def test_command_executor_returns_blocked_report_on_invalid_json(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor((sys.executable, "-c", "import sys; sys.stdout.write('not json')")),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.executor_failure_kind == ExecutorFailureKind.INVALID_JSON


def test_command_executor_returns_blocked_report_on_invalid_envelope(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (
                sys.executable,
                "-c",
                (
                    "import json, sys; "
                    "json.dump({"
                    "'protocol_version': 'codemesh.execution.v1', "
                    "'report': {}"
                    "}, sys.stdout)"
                ),
            )
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.executor_failure_kind == ExecutorFailureKind.INVALID_RESPONSE_ENVELOPE


def test_command_executor_uses_request_codebase_root_as_cwd(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (
                sys.executable,
                "-c",
                (
                    "import json, os, sys; "
                    "payload=json.load(sys.stdin); "
                    "json.dump({"
                    "'task_id': payload['task_id'], "
                    "'mode': payload['mode'], "
                    "'status': 'succeeded', "
                    "'summary': os.getcwd(), "
                    "'changed_files': [], "
                    "'tests_run': payload['contract']['tests'], "
                    "'decisions': ['cwd captured'], "
                    "'docs_updated': [], "
                    "'unresolved_risks': []"
                    "}, sys.stdout)"
                ),
            )
        ),
        request,
    )

    assert report.summary == str(tmp_path)


def test_codex_cli_executor_wraps_request_in_protocol_envelope(tmp_path) -> None:
    capture_path = tmp_path / "payload.json"
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
        context_summary="latest revise first",
    )

    report = ExecutionService().run(
        CodexCliExecutor(
            (
                sys.executable,
                "-c",
                (
                    "import json, pathlib, sys; "
                    f"capture=pathlib.Path({capture_path.as_posix()!r}); "
                    "payload=json.load(sys.stdin); "
                    "capture.write_text(json.dumps(payload), encoding='utf-8'); "
                    "json.dump({"
                    "'protocol_version': payload['protocol_version'], "
                    "'report': {"
                    "'task_id': payload['request']['task_id'], "
                    "'mode': payload['request']['mode'], "
                    "'status': 'succeeded', "
                    "'summary': 'codex cli executor completed task', "
                    "'changed_files': ['src/codemesh/app/__init__.py'], "
                    "'tests_run': payload['request']['contract']['tests'], "
                    "'decisions': ['used codex cli executor'], "
                    "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
                    "'unresolved_risks': []"
                    "}"
                    "}, sys.stdout)"
                ),
            )
        ),
        request,
    )

    payload = json.loads(capture_path.read_text(encoding="utf-8"))
    assert payload["protocol_version"] == "codemesh.execution.v1"
    assert payload["executor"] == "codex_cli"
    assert payload["request"]["task_id"] == "T-1"
    assert payload["scope"]["owned_paths"] == ["src/codemesh/app/"]
    assert payload["scope"]["readable_paths"] == ["src/codemesh/shared/"]
    assert payload["scope"]["docs"] == [
        "src/codemesh/app/PROCESS.md",
        "src/codemesh/app/README.md",
    ]
    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.summary == "codex cli executor completed task"


def test_command_executor_accepts_enveloped_response(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (
                sys.executable,
                "-c",
                (
                    "import json, sys; "
                    "payload=json.load(sys.stdin); "
                    "json.dump({"
                    "'protocol_version': 'codemesh.execution.v1', "
                    "'report': {"
                    "'task_id': payload['task_id'], "
                    "'mode': payload['mode'], "
                    "'status': 'succeeded', "
                    "'summary': 'wrapped response ok', "
                    "'changed_files': ['src/codemesh/app/__init__.py'], "
                    "'tests_run': payload['contract']['tests'], "
                    "'decisions': ['used wrapped response'], "
                    "'docs_updated': [], "
                    "'unresolved_risks': []"
                    "}"
                    "}, sys.stdout)"
                ),
            )
        ),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.summary == "wrapped response ok"
