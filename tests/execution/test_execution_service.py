from __future__ import annotations

import json
import sys

import pytest
from pydantic import ValidationError

from codemesh.execution import (
    AdapterFailureCategory,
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
    infer_execution_mode,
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


def write_counter_script(tmp_path, name: str, source: str):
    script_path = tmp_path / name
    script_path.write_text(source)
    return script_path


def test_stub_executor_returns_success_report() -> None:
    request = build_execution_request(build_contract(), mode=ExecutorMode.BUILD)

    report = ExecutionService().run(
        StubExecutor(docs_updated=("src/codemesh/app/PROCESS.md",)),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.changed_files == ("src/codemesh/app/__init__.py",)
    assert report.docs_updated == ("src/codemesh/app/PROCESS.md",)


def test_stub_executor_materializes_minimal_package_surface(tmp_path) -> None:
    request = build_execution_request(
        build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=tmp_path,
    )

    ExecutionService().run(StubExecutor(), request)

    assert (tmp_path / "src" / "codemesh" / "app" / "__init__.py").exists()
    assert not (tmp_path / "tests" / "app" / "test_bootstrap.py").exists()
    assert (tmp_path / "src" / "codemesh" / "app" / "README.md").exists()
    assert (tmp_path / "src" / "codemesh" / "app" / "PROCESS.md").exists()


def test_stub_executor_creates_owned_test_directory_with_branch_evidence_file(tmp_path) -> None:
    contract = build_contract().model_copy(
        update={
            "tests": ("tests/app/",),
            "filesystem_scope": FilesystemScope(
                owned_paths=("src/codemesh/app/", "tests/app/"),
                readable_paths=("src/codemesh/shared/",),
            ),
        }
    )
    request = build_execution_request(
        contract,
        mode=ExecutorMode.BUILD,
        codebase_root=tmp_path,
    )

    ExecutionService().run(StubExecutor(), request)

    test_root = tmp_path / "tests" / "app"
    assert test_root.exists()
    assert (test_root / "test_branch_stub_app.py").exists()


def test_stub_executor_materializes_branch_level_test_evidence_when_test_scope_is_owned(
    tmp_path,
) -> None:
    contract = build_contract().model_copy(
        update={
            "filesystem_scope": FilesystemScope(
                owned_paths=("src/codemesh/app/", "tests/app/"),
                readable_paths=("src/codemesh/shared/",),
            ),
        }
    )
    request = build_execution_request(
        contract,
        mode=ExecutorMode.BUILD,
        codebase_root=tmp_path,
    )

    ExecutionService().run(StubExecutor(), request)

    assert (tmp_path / "tests" / "app").exists()
    assert (tmp_path / "tests" / "app" / "test_bootstrap.py").exists()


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


def test_build_execution_request_infers_verify_mode_from_contract_title() -> None:
    verify_contract = build_contract().model_copy(
        update={"title": "verify app approved slice"}
    )

    request = build_execution_request(verify_contract)

    assert request.mode == ExecutorMode.VERIFY


def test_infer_execution_mode_defaults_to_build_for_implementation_work() -> None:
    assert infer_execution_mode(build_contract()) == ExecutorMode.BUILD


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
            ),
            timeout_seconds=1.5,
        ),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.task_id == "T-1"
    assert report.docs_updated == ("src/codemesh/app/PROCESS.md",)
    assert report.adapter_retry_count == 0
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds == 1.5


def test_command_executor_sets_no_bytecode_env_for_child_process(tmp_path) -> None:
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
                    "'summary': 'external executor completed task', "
                    "'changed_files': ['src/codemesh/app/__init__.py'], "
                    "'tests_run': payload['contract']['tests'], "
                    "'decisions': [os.environ.get('PYTHONDONTWRITEBYTECODE', 'missing')], "
                    "'docs_updated': ['src/codemesh/app/PROCESS.md'], "
                    "'unresolved_risks': []"
                    "}, sys.stdout)"
                ),
            ),
        ),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.decisions[0] == "1"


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
    assert report.adapter_retry_count == 0
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.EXIT_NONZERO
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
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.START_FAILED
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_START_FAILED


def test_command_executor_returns_retryable_blocked_report_on_timeout(tmp_path) -> None:
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, "-c", "import time; time.sleep(1)"),
            timeout_seconds=0.05,
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.RETRY
    assert report.adapter_retry_count == 0
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds == 0.05
    assert report.adapter_failure_category == AdapterFailureCategory.TIMEOUT
    assert report.blocked_reason == "command executor timed out after 0.05 seconds"
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_TIMEOUT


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
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.PROTOCOL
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
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.PROTOCOL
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
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.PROTOCOL
    assert report.executor_failure_kind == ExecutorFailureKind.INVALID_RESPONSE_ENVELOPE


def test_command_executor_retries_timeout_before_blocking(tmp_path) -> None:
    attempts_path = tmp_path / "timeout_attempts.txt"
    script_path = write_counter_script(
        tmp_path,
        "timeout_executor.py",
        (
            "from pathlib import Path\n"
            "import sys\n"
            "import time\n"
            "\n"
            "attempts_path = Path(sys.argv[1])\n"
            "attempts = int(attempts_path.read_text()) if attempts_path.exists() else 0\n"
            "attempts_path.write_text(str(attempts + 1))\n"
            "time.sleep(0.2)\n"
        ),
    )
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, str(script_path), str(attempts_path)),
            timeout_seconds=0.05,
            max_retries=2,
            retry_on_timeout=True,
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.RETRY
    assert report.adapter_retry_count == 2
    assert report.adapter_attempt_count == 3
    assert report.adapter_timeout_seconds == 0.05
    assert report.adapter_failure_category == AdapterFailureCategory.TIMEOUT
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_TIMEOUT
    assert report.blocked_reason == "command executor timed out after 0.05 seconds"
    assert attempts_path.read_text() == "3"


def test_command_executor_retries_retryable_nonzero_exit_codes(tmp_path) -> None:
    attempts_path = tmp_path / "retryable_exit_attempts.txt"
    script_path = write_counter_script(
        tmp_path,
        "retryable_exit_executor.py",
        (
            "from pathlib import Path\n"
            "import sys\n"
            "\n"
            "attempts_path = Path(sys.argv[1])\n"
            "attempts = int(attempts_path.read_text()) if attempts_path.exists() else 0\n"
            "attempts_path.write_text(str(attempts + 1))\n"
            "sys.stderr.write('retryable exit')\n"
            "raise SystemExit(7)\n"
        ),
    )
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, str(script_path), str(attempts_path)),
            max_retries=2,
            retryable_exit_codes=(7,),
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.RETRY
    assert report.adapter_retry_count == 2
    assert report.adapter_attempt_count == 3
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.EXIT_NONZERO
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_EXIT_NONZERO
    assert report.blocked_reason == "retryable exit"
    assert attempts_path.read_text() == "3"


def test_command_executor_skips_retry_for_non_retryable_exit_code(tmp_path) -> None:
    attempts_path = tmp_path / "non_retryable_exit_attempts.txt"
    script_path = write_counter_script(
        tmp_path,
        "non_retryable_exit_executor.py",
        (
            "from pathlib import Path\n"
            "import sys\n"
            "\n"
            "attempts_path = Path(sys.argv[1])\n"
            "attempts = int(attempts_path.read_text()) if attempts_path.exists() else 0\n"
            "attempts_path.write_text(str(attempts + 1))\n"
            "sys.stderr.write('fatal exit')\n"
            "raise SystemExit(9)\n"
        ),
    )
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, str(script_path), str(attempts_path)),
            max_retries=2,
            retryable_exit_codes=(7,),
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.ESCALATE
    assert report.adapter_retry_count == 0
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds is None
    assert report.adapter_failure_category == AdapterFailureCategory.EXIT_NONZERO
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_EXIT_NONZERO
    assert report.blocked_reason == "fatal exit"
    assert attempts_path.read_text() == "1"


def test_command_executor_default_retry_policy_preserves_legacy_behavior(tmp_path) -> None:
    attempts_path = tmp_path / "legacy_timeout_attempts.txt"
    script_path = write_counter_script(
        tmp_path,
        "legacy_timeout_executor.py",
        (
            "from pathlib import Path\n"
            "import sys\n"
            "import time\n"
            "\n"
            "attempts_path = Path(sys.argv[1])\n"
            "attempts = int(attempts_path.read_text()) if attempts_path.exists() else 0\n"
            "attempts_path.write_text(str(attempts + 1))\n"
            "time.sleep(0.2)\n"
        ),
    )
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, str(script_path), str(attempts_path)),
            timeout_seconds=0.05,
        ),
        request,
    )

    assert report.status == ExecutionStatus.BLOCKED
    assert report.retry_directive == RetryDirective.RETRY
    assert report.adapter_retry_count == 0
    assert report.adapter_attempt_count == 1
    assert report.adapter_timeout_seconds == 0.05
    assert report.adapter_failure_category == AdapterFailureCategory.TIMEOUT
    assert report.executor_failure_kind == ExecutorFailureKind.COMMAND_TIMEOUT
    assert attempts_path.read_text() == "1"


def test_command_executor_reports_attempts_on_success_after_retry(tmp_path) -> None:
    attempts_path = tmp_path / "successful_retry_attempts.txt"
    script_path = write_counter_script(
        tmp_path,
        "successful_retry_executor.py",
        (
            "from pathlib import Path\n"
            "import json\n"
            "import sys\n"
            "\n"
            "payload = json.load(sys.stdin)\n"
            "attempts_path = Path(sys.argv[1])\n"
            "attempts = int(attempts_path.read_text()) if attempts_path.exists() else 0\n"
            "attempts_path.write_text(str(attempts + 1))\n"
            "if attempts < 2:\n"
            "    sys.stderr.write('retry me')\n"
            "    raise SystemExit(7)\n"
            "json.dump({\n"
            "    'task_id': payload['task_id'],\n"
            "    'mode': payload['mode'],\n"
            "    'status': 'succeeded',\n"
            "    'summary': 'eventually succeeded',\n"
            "    'changed_files': ['src/codemesh/app/__init__.py'],\n"
            "    'tests_run': payload['contract']['tests'],\n"
            "    'decisions': ['adapter retry succeeded'],\n"
            "    'docs_updated': [],\n"
            "    'unresolved_risks': []\n"
            "}, sys.stdout)\n"
        ),
    )
    request = ExecutionRequest(
        task_id="T-1",
        contract=build_contract(),
        mode=ExecutorMode.BUILD,
        codebase_root=str(tmp_path),
    )

    report = ExecutionService().run(
        CommandCodexExecutor(
            (sys.executable, str(script_path), str(attempts_path)),
            max_retries=2,
            retryable_exit_codes=(7,),
        ),
        request,
    )

    assert report.status == ExecutionStatus.SUCCEEDED
    assert report.summary == "eventually succeeded"
    assert report.adapter_retry_count == 2
    assert report.adapter_attempt_count == 3
    assert report.adapter_timeout_seconds is None
    assert attempts_path.read_text() == "3"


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
