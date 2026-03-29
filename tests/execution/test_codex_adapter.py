from __future__ import annotations

from pathlib import Path

from codemesh.execution.codex_adapter import (
    _path_matches_rule,
    _snapshot_rules,
    build_codex_prompt,
    classify_changed_paths,
    parse_execution_envelope,
)
from codemesh.execution.models import ExecutorMode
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


def test_parse_execution_envelope_accepts_v1_payload() -> None:
    contract = build_contract()
    payload = {
        "protocol_version": "codemesh.execution.v1",
        "executor": "codex_cli",
        "request": {
            "task_id": "T-1",
            "contract": contract.model_dump(mode="json"),
            "mode": "build",
            "codebase_root": ".",
        },
        "scope": {
            "owned_paths": ["src/codemesh/app/"],
            "readable_paths": ["src/codemesh/shared/"],
            "forbidden_paths": [],
            "docs": ["src/codemesh/app/PROCESS.md"],
            "tests": ["tests/app/"],
            "inputs": [],
            "outputs": [],
        },
    }

    envelope = parse_execution_envelope(payload)

    assert envelope.request.task_id == "T-1"
    assert envelope.request.mode == ExecutorMode.BUILD
    assert envelope.scope.owned_paths == ("src/codemesh/app/",)


def test_parse_execution_envelope_accepts_raw_request_payload() -> None:
    contract = build_contract()
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }

    envelope = parse_execution_envelope(payload)

    assert envelope.request.task_id == "T-1"
    assert envelope.scope.owned_paths == contract.filesystem_scope.owned_paths
    assert envelope.scope.docs == contract.docs


def test_build_codex_prompt_contains_scope_and_cycle() -> None:
    contract = build_contract()
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }
    envelope = parse_execution_envelope(payload)

    prompt = build_codex_prompt(envelope)

    assert "Task ID: T-1" in prompt
    assert "Owned paths (writable):" in prompt
    assert "cycle: implement_test_document" in prompt


def test_classify_changed_paths_identifies_scope_violations() -> None:
    contract = build_contract().model_copy(
        update={
            "docs": ("src/codemesh/app/PROCESS.md",),
        }
    )
    payload = {
        "task_id": "T-1",
        "contract": contract.model_dump(mode="json"),
        "mode": "build",
        "codebase_root": ".",
    }
    envelope = parse_execution_envelope(payload)
    changed = (
        "src/codemesh/app/service.py",
        "src/codemesh/app/PROCESS.md",
        "src/codemesh/shared/escape.py",
    )

    changed_files, docs_updated, violations = classify_changed_paths(
        changed_paths=changed,
        envelope=envelope,
    )

    assert changed_files == ("src/codemesh/app/service.py", "src/codemesh/app/PROCESS.md")
    assert docs_updated == ("src/codemesh/app/PROCESS.md",)
    assert violations == ("src/codemesh/shared/escape.py",)


def test_path_rule_matching_handles_prefix_and_exact() -> None:
    assert _path_matches_rule("src/codemesh/app/a.py", "src/codemesh/app/")
    assert _path_matches_rule("src/codemesh/app/PROCESS.md", "src/codemesh/app/PROCESS.md")
    assert not _path_matches_rule("src/codemesh/shared/a.py", "src/codemesh/app/")


def test_snapshot_rules_tracks_create_modify_delete(tmp_path: Path) -> None:
    root = tmp_path
    app_dir = root / "src/codemesh/app"
    app_dir.mkdir(parents=True)
    file_path = app_dir / "service.py"
    file_path.write_text("a = 1\n", encoding="utf-8")
    rules = ("src/codemesh/app/",)

    first = _snapshot_rules(root, rules)
    file_path.write_text("a = 2\n", encoding="utf-8")
    second = _snapshot_rules(root, rules)
    file_path.unlink()
    third = _snapshot_rules(root, rules)

    assert first != second
    assert second != third
