from __future__ import annotations

import ast
import json
import shutil
import subprocess
from enum import StrEnum
from hashlib import sha256
from pathlib import Path

from codemesh.shared import utc_now

WORKSPACE_METADATA_FILENAME = ".codemesh-workspace.json"
WORKSPACE_TOMBSTONE_SUFFIX = ".codemesh-workspace.finalized.json"
IGNORED_WORKSPACE_NAMES = (
    ".codemesh",
    ".git",
    WORKSPACE_METADATA_FILENAME,
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
)

ROOT_RUNTIME_FILES = (
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "pytest.ini",
    "mypy.ini",
    "ruff.toml",
    ".ruff.toml",
    ".coveragerc",
    "setup.cfg",
)


class WorkspaceMergeConflictError(RuntimeError):
    pass


class WorkspaceRecoveryError(RuntimeError):
    pass


class WorkspaceMode(StrEnum):
    COPY = "copy"
    GIT_WORKTREE = "git_worktree"


class WorkspaceLifecycleStatus(StrEnum):
    ACTIVE = "active"
    RETAINED = "retained"
    MERGED = "merged"
    MERGE_BLOCKED = "merge_blocked"
    CLEANED = "cleaned"


class WorkspaceRecoveryAction(StrEnum):
    OPEN = "open"
    RETRY = "retry"
    MANUAL_RESOLUTION = "manual_resolution"
    CLEANUP = "cleanup"
    NONE = "none"


class WorkspaceRecoveryCommand(StrEnum):
    RETRY = "retry"
    CLEANUP = "cleanup"


class WorkspaceRecoveryState(StrEnum):
    LIVE = "live"
    RETRYABLE = "retryable"
    MANUAL_INTERVENTION = "manual_intervention"
    CLEANUP_READY = "cleanup_ready"
    FINALIZED = "finalized"


class WorkspaceMergeBlockReason(StrEnum):
    INVALID_METADATA = "invalid_metadata"
    OUT_OF_SCOPE_CHANGES = "out_of_scope_changes"
    PROJECT_ROOT_DRIFTED = "project_root_drifted"
    TARGET_BRANCH_MISMATCH = "target_branch_mismatch"
    GIT_MERGE_FAILED = "git_merge_failed"


RETRYABLE_MERGE_BLOCK_REASONS = frozenset(
    {
        WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED,
        WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH,
    }
)


def prepare_task_workspace(
    *,
    project_root: str | Path,
    workspace_root: str | Path,
    mission_id: str,
    task_id: str,
    owned_paths: tuple[str, ...] = (),
    managed_paths: tuple[str, ...] | None = None,
    readable_paths: tuple[str, ...] = (),
    docs: tuple[str, ...] = (),
    tests: tuple[str, ...] = (),
    merge_strategy: str | None = None,
    target_branch: str | None = None,
    branch_name: str | None = None,
) -> Path:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    task_workspace = resolved_workspace_root / mission_id / task_id

    _remove_workspace_tombstone(task_workspace)
    if task_workspace.exists():
        cleanup_task_workspace(
            project_root=resolved_project_root,
            workspace_root=task_workspace,
            drop_branch=True,
        )

    task_workspace.parent.mkdir(parents=True, exist_ok=True)
    resolved_managed_paths = _normalize_workspace_paths(managed_paths or owned_paths)
    visible_paths = _build_workspace_visible_paths(
        project_root=resolved_project_root,
        owned_paths=owned_paths,
        readable_paths=readable_paths,
        docs=docs,
        tests=tests,
    )
    workspace_mode = WorkspaceMode.COPY
    git_ref = None
    if merge_strategy == "task_branch" and is_git_repository(resolved_project_root):
        workspace_mode, git_ref = _prepare_git_worktree(
            project_root=resolved_project_root,
            workspace_path=task_workspace,
            target_branch=target_branch,
            branch_name=branch_name,
            visible_paths=visible_paths,
        )
    if workspace_mode == WorkspaceMode.COPY:
        _copy_workspace_scope(
            project_root=resolved_project_root,
            workspace_root=task_workspace,
            visible_paths=visible_paths,
        )
    _write_workspace_metadata(
        workspace_path=task_workspace,
        project_root=resolved_project_root,
        mission_id=mission_id,
        task_id=task_id,
        owned_paths=owned_paths,
        managed_paths=resolved_managed_paths,
        readable_paths=readable_paths,
        docs=docs,
        tests=tests,
        visible_paths=visible_paths,
        merge_strategy=merge_strategy,
        target_branch=target_branch,
        branch_name=branch_name,
        workspace_mode=workspace_mode,
        git_ref=git_ref,
    )
    return task_workspace


def merge_task_workspace(
    *,
    project_root: str | Path,
    workspace_root: str | Path,
    owned_paths: tuple[str, ...],
    managed_paths: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    metadata = _load_workspace_metadata(resolved_workspace_root)
    resolved_managed_paths = _normalize_workspace_paths(managed_paths or owned_paths)
    _assert_workspace_is_mergeable(
        project_root=resolved_project_root,
        workspace_root=resolved_workspace_root,
        managed_paths=resolved_managed_paths,
    )
    if metadata.get("workspace_mode") == WorkspaceMode.GIT_WORKTREE.value:
        merged_paths = _merge_git_worktree_workspace(
            project_root=resolved_project_root,
            workspace_root=resolved_workspace_root,
            managed_paths=resolved_managed_paths,
            metadata=metadata,
        )
    else:
        merged_paths = _merge_copy_workspace(
            project_root=resolved_project_root,
            workspace_root=resolved_workspace_root,
            managed_paths=resolved_managed_paths,
        )
    mark_task_workspace(
        workspace_root=resolved_workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.MERGED,
        merged_paths=merged_paths,
        reason="merge_completed",
    )
    return merged_paths


def cleanup_task_workspace(
    *,
    project_root: str | Path,
    workspace_root: str | Path,
    drop_branch: bool = False,
) -> bool:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    if not resolved_workspace_root.exists():
        return False

    metadata = _load_workspace_metadata(resolved_workspace_root)
    merged_paths = _string_tuple(metadata.get("merged_paths"))
    mark_task_workspace(
        workspace_root=resolved_workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.CLEANED,
        merged_paths=merged_paths,
        reason="cleanup_completed",
        persist_tombstone=True,
    )
    workspace_mode = metadata.get("workspace_mode")
    branch_name = metadata.get("branch_name")
    if workspace_mode == WorkspaceMode.GIT_WORKTREE.value:
        _remove_git_worktree(
            project_root=resolved_project_root,
            workspace_root=resolved_workspace_root,
        )
        if drop_branch and isinstance(branch_name, str) and branch_name:
            _delete_git_branch(
                project_root=resolved_project_root,
                branch_name=branch_name,
            )

    if resolved_workspace_root.exists():
        shutil.rmtree(resolved_workspace_root)
    return True


def mark_task_workspace(
    *,
    workspace_root: str | Path,
    lifecycle_status: WorkspaceLifecycleStatus,
    merged_paths: tuple[str, ...] = (),
    reason: str | None = None,
    merge_block_reason: WorkspaceMergeBlockReason | None = None,
    merge_block_detail: str | None = None,
    persist_tombstone: bool = False,
) -> dict[str, object]:
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    metadata = read_task_workspace_record(resolved_workspace_root)
    if not metadata:
        metadata = {"workspace_root": str(resolved_workspace_root)}
    mergeable = lifecycle_status == WorkspaceLifecycleStatus.ACTIVE
    metadata.update(
        {
            "lifecycle_status": lifecycle_status.value,
            "workspace_exists": not persist_tombstone,
            "merged_paths": list(merged_paths),
            "finalized_reason": reason,
            "mergeable": mergeable,
            "merge_block_reason": (
                merge_block_reason.value if merge_block_reason is not None else None
            ),
            "merge_block_detail": merge_block_detail,
            "last_transition_at": utc_now().isoformat(),
        }
    )
    metadata.update(_derive_workspace_recovery_fields(metadata))
    target_path = (
        _workspace_tombstone_path(resolved_workspace_root)
        if persist_tombstone
        else resolved_workspace_root / WORKSPACE_METADATA_FILENAME
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return metadata


def mark_task_workspace_merge_blocked(
    *,
    workspace_root: str | Path,
    reason: WorkspaceMergeBlockReason,
    detail: str,
) -> dict[str, object]:
    return mark_task_workspace(
        workspace_root=workspace_root,
        lifecycle_status=WorkspaceLifecycleStatus.MERGE_BLOCKED,
        reason=None,
        merge_block_reason=reason,
        merge_block_detail=detail,
    )


def read_task_workspace_record(workspace_root: str | Path) -> dict[str, object]:
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    metadata_path = resolved_workspace_root / WORKSPACE_METADATA_FILENAME
    if metadata_path.exists():
        return _enrich_workspace_metadata(_load_json_dict(metadata_path))
    tombstone_path = _workspace_tombstone_path(resolved_workspace_root)
    if tombstone_path.exists():
        return _enrich_workspace_metadata(_load_json_dict(tombstone_path))
    return {}


def execute_workspace_recovery_action(
    *,
    project_root: str | Path,
    workspace_root: str | Path,
    owned_paths: tuple[str, ...],
    managed_paths: tuple[str, ...] | None = None,
    action: WorkspaceRecoveryCommand | str,
) -> dict[str, object]:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    metadata = read_task_workspace_record(resolved_workspace_root)
    if not metadata:
        raise WorkspaceRecoveryError("workspace metadata is not available for recovery")
    resolved_action = _resolve_workspace_recovery_command(action)
    if resolved_action == WorkspaceRecoveryCommand.RETRY:
        return _retry_workspace_merge(
            project_root=resolved_project_root,
            workspace_root=resolved_workspace_root,
            managed_paths=_normalize_workspace_paths(managed_paths or owned_paths),
            metadata=metadata,
        )
    return _cleanup_workspace_recovery(
        project_root=resolved_project_root,
        workspace_root=resolved_workspace_root,
        metadata=metadata,
    )


def _merge_copy_workspace(
    *,
    project_root: Path,
    workspace_root: Path,
    managed_paths: tuple[str, ...],
) -> tuple[str, ...]:
    merged_paths: list[str] = []

    for managed_path in managed_paths:
        normalized_path = managed_path.rstrip("/")
        if not normalized_path:
            continue
        source_path = workspace_root / normalized_path
        target_path = project_root / normalized_path
        if not source_path.exists():
            continue
        if source_path.is_dir():
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                source_path,
                target_path,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(*IGNORED_WORKSPACE_NAMES),
            )
            merged_paths.append(f"{normalized_path}/")
            continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target_path)
        merged_paths.append(normalized_path)

    return tuple(merged_paths)


def _retry_workspace_merge(
    *,
    project_root: Path,
    workspace_root: Path,
    managed_paths: tuple[str, ...],
    metadata: dict[str, object],
) -> dict[str, object]:
    lifecycle_status = metadata.get("lifecycle_status")
    if lifecycle_status != WorkspaceLifecycleStatus.MERGE_BLOCKED.value:
        raise WorkspaceRecoveryError(
            "workspace retry only supports merge_blocked workspaces"
        )
    merge_block_reason = _parse_workspace_merge_block_reason(metadata)
    if merge_block_reason not in RETRYABLE_MERGE_BLOCK_REASONS:
        reason = metadata.get("merge_block_reason")
        raise WorkspaceRecoveryError(
            "workspace retry is only allowed for retryable merge_blocked "
            f"reasons; current={reason!r}"
        )
    if not workspace_root.exists():
        raise WorkspaceRecoveryError(
            "workspace directory is not available for retry"
        )
    _prepare_workspace_for_retry(
        project_root=project_root,
        workspace_root=workspace_root,
        managed_paths=managed_paths,
        merge_block_reason=merge_block_reason,
    )
    try:
        merge_task_workspace(
            project_root=project_root,
            workspace_root=workspace_root,
            owned_paths=managed_paths,
            managed_paths=managed_paths,
        )
    except WorkspaceMergeConflictError as exc:
        raise WorkspaceRecoveryError(f"workspace retry failed: {exc}") from exc
    return read_task_workspace_record(workspace_root)


def _cleanup_workspace_recovery(
    *,
    project_root: Path,
    workspace_root: Path,
    metadata: dict[str, object],
) -> dict[str, object]:
    cleanup_safe = metadata.get("cleanup_safe") is True
    terminal = metadata.get("terminal") is True
    if not cleanup_safe and not terminal:
        raise WorkspaceRecoveryError(
            "workspace cleanup is only allowed for cleanup_ready or terminal workspaces"
        )
    cleanup_task_workspace(
        project_root=project_root,
        workspace_root=workspace_root,
        drop_branch=cleanup_safe,
    )
    return read_task_workspace_record(workspace_root)


def _merge_git_worktree_workspace(
    *,
    project_root: Path,
    workspace_root: Path,
    managed_paths: tuple[str, ...],
    metadata: dict[str, object],
) -> tuple[str, ...]:
    branch_name = metadata.get("branch_name")
    target_branch = metadata.get("target_branch")
    if not isinstance(branch_name, str) or not branch_name:
        detail = "git worktree metadata is missing branch_name"
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.INVALID_METADATA,
            detail=detail,
        )
        raise WorkspaceMergeConflictError(detail)
    if not isinstance(target_branch, str) or not target_branch:
        detail = "git worktree metadata is missing target_branch"
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.INVALID_METADATA,
            detail=detail,
        )
        raise WorkspaceMergeConflictError(detail)

    changed_paths = _collect_workspace_changes(workspace_root)
    changed_paths = tuple(
        path for path in changed_paths if not _is_ignored_path(Path(path))
    )
    out_of_scope = tuple(
        path for path in changed_paths if not _path_is_within_owned_scope(path, managed_paths)
    )
    if out_of_scope:
        detail = "workspace changed files outside owned_paths: " + ", ".join(out_of_scope)
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.OUT_OF_SCOPE_CHANGES,
            detail=detail,
        )
        raise WorkspaceMergeConflictError(detail)

    if changed_paths:
        _run_git_command(workspace_root, "add", "-A", "--", *managed_paths)
        staged_paths = _git_name_only(workspace_root, "diff", "--cached", "--name-only")
        if staged_paths:
            _run_git_command(
                workspace_root,
                "commit",
                "-m",
                f"CodeMesh task merge for {metadata.get('task_id', 'unknown-task')}",
            )

    current_branch = _run_git_command(
        project_root,
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
    ).stdout.strip()
    if current_branch != target_branch:
        detail = (
            f"target branch {target_branch!r} is not checked out at project_root "
            f"(current: {current_branch!r}); refusing automatic git merge"
        )
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.TARGET_BRANCH_MISMATCH,
            detail=detail,
        )
        raise WorkspaceMergeConflictError(detail)

    try:
        merge_base = _run_git_command(
            project_root,
            "merge-base",
            target_branch,
            branch_name,
        ).stdout.strip()
        branch_head = _run_git_command(
            project_root,
            "rev-parse",
            branch_name,
        ).stdout.strip()
        if merge_base == branch_head:
            return changed_paths
        _run_git_command(project_root, "merge", "--no-ff", "--no-edit", branch_name)
    except (OSError, subprocess.CalledProcessError) as exc:
        try:
            _run_git_command(project_root, "merge", "--abort")
        except (OSError, subprocess.CalledProcessError):
            pass
        detail = getattr(exc, "stderr", "") or getattr(exc, "stdout", "") or str(exc)
        message = f"git merge from {branch_name} into {target_branch} failed: {detail.strip()}"
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.GIT_MERGE_FAILED,
            detail=message,
        )
        raise WorkspaceMergeConflictError(message) from exc
    return changed_paths


def _write_workspace_metadata(
    *,
    workspace_path: Path,
    project_root: Path,
    mission_id: str,
    task_id: str,
    owned_paths: tuple[str, ...],
    managed_paths: tuple[str, ...],
    readable_paths: tuple[str, ...],
    docs: tuple[str, ...],
    tests: tuple[str, ...],
    visible_paths: tuple[str, ...],
    merge_strategy: str | None,
    target_branch: str | None,
    branch_name: str | None,
    workspace_mode: WorkspaceMode,
    git_ref: str | None,
) -> None:
    metadata_path = workspace_path / WORKSPACE_METADATA_FILENAME
    metadata: dict[str, object] = {
        "mission_id": mission_id,
        "project_root": str(project_root),
        "task_id": task_id,
        "workspace_root": str(workspace_path),
        "owned_paths": list(owned_paths),
        "managed_paths": list(managed_paths),
        "readable_paths": list(readable_paths),
        "docs": list(docs),
        "tests": list(tests),
        "visible_paths": list(visible_paths),
        "base_snapshot": _snapshot_owned_paths(project_root, managed_paths),
        "merge_strategy": merge_strategy,
        "target_branch": target_branch,
        "branch_name": branch_name,
        "workspace_mode": workspace_mode.value,
        "git_ref": git_ref,
        "lifecycle_status": WorkspaceLifecycleStatus.ACTIVE.value,
        "workspace_exists": True,
        "mergeable": True,
        "merged_paths": [],
        "finalized_reason": None,
        "merge_block_reason": None,
        "merge_block_detail": None,
        "last_transition_at": utc_now().isoformat(),
    }
    metadata.update(_derive_workspace_recovery_fields(metadata))
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )


def _write_workspace_metadata_record(
    workspace_root: Path,
    metadata: dict[str, object],
) -> None:
    metadata_path = workspace_root / WORKSPACE_METADATA_FILENAME
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _prepare_workspace_for_retry(
    *,
    project_root: Path,
    workspace_root: Path,
    managed_paths: tuple[str, ...],
    merge_block_reason: WorkspaceMergeBlockReason,
) -> None:
    metadata = _load_workspace_metadata(workspace_root)
    if not metadata:
        raise WorkspaceRecoveryError("workspace metadata is not available for retry")
    if merge_block_reason == WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED:
        metadata["base_snapshot"] = _snapshot_owned_paths(project_root, managed_paths)
    metadata.update(
        {
            "lifecycle_status": WorkspaceLifecycleStatus.ACTIVE.value,
            "workspace_exists": True,
            "mergeable": True,
            "finalized_reason": None,
            "merge_block_reason": None,
            "merge_block_detail": None,
            "last_transition_at": utc_now().isoformat(),
        }
    )
    metadata.update(_derive_workspace_recovery_fields(metadata))
    _write_workspace_metadata_record(workspace_root, metadata)


def _assert_workspace_is_mergeable(
    *,
    project_root: Path,
    workspace_root: Path,
    managed_paths: tuple[str, ...],
) -> None:
    metadata = _load_workspace_metadata(workspace_root)
    if not metadata:
        return
    lifecycle_status = metadata.get("lifecycle_status")
    if lifecycle_status not in {None, WorkspaceLifecycleStatus.ACTIVE.value}:
        raise WorkspaceMergeConflictError(
            f"workspace is not active and cannot be merged again: {lifecycle_status!r}"
        )
    stored_snapshot = metadata.get("base_snapshot")
    if not isinstance(stored_snapshot, dict):
        return

    current_snapshot = _snapshot_owned_paths(project_root, managed_paths)
    if current_snapshot != stored_snapshot:
        detail = (
            "project root drifted since workspace creation; refusing to merge stale workspace"
        )
        mark_task_workspace_merge_blocked(
            workspace_root=workspace_root,
            reason=WorkspaceMergeBlockReason.PROJECT_ROOT_DRIFTED,
            detail=detail,
        )
        raise WorkspaceMergeConflictError(detail)


def _snapshot_owned_paths(
    root: Path,
    managed_paths: tuple[str, ...],
) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for managed_path in managed_paths:
        normalized_path = managed_path.rstrip("/")
        if not normalized_path:
            continue
        source_path = root / normalized_path
        if source_path.is_file():
            snapshot[normalized_path] = _file_hash(source_path)
            continue
        if not source_path.is_dir():
            continue
        for candidate in source_path.rglob("*"):
            if not candidate.is_file() or _is_ignored_path(candidate):
                continue
            relative_path = candidate.relative_to(root).as_posix()
            snapshot[relative_path] = _file_hash(candidate)
    return snapshot


def _file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _load_workspace_metadata(workspace_root: Path) -> dict[str, object]:
    metadata_path = workspace_root / WORKSPACE_METADATA_FILENAME
    if not metadata_path.exists():
        return {}
    return _enrich_workspace_metadata(_load_json_dict(metadata_path))


def _load_json_dict(path: Path) -> dict[str, object]:
    raw_metadata = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw_metadata, dict):
        return {}
    return raw_metadata


def _resolve_workspace_recovery_command(
    action: WorkspaceRecoveryCommand | str,
) -> WorkspaceRecoveryCommand:
    if isinstance(action, WorkspaceRecoveryCommand):
        return action
    try:
        return WorkspaceRecoveryCommand(action)
    except ValueError as exc:
        raise WorkspaceRecoveryError(
            f"unsupported workspace recovery action {action!r}"
        ) from exc


def _parse_workspace_merge_block_reason(
    metadata: dict[str, object],
) -> WorkspaceMergeBlockReason | None:
    reason = metadata.get("merge_block_reason")
    if not isinstance(reason, str):
        return None
    try:
        return WorkspaceMergeBlockReason(reason)
    except ValueError:
        return None


def _enrich_workspace_metadata(metadata: dict[str, object]) -> dict[str, object]:
    if not metadata:
        return {}
    enriched = dict(metadata)
    if not isinstance(enriched.get("last_transition_at"), str):
        enriched["last_transition_at"] = None
    enriched.update(_derive_workspace_recovery_fields(enriched))
    return enriched


def _derive_workspace_recovery_fields(metadata: dict[str, object]) -> dict[str, object]:
    lifecycle_raw = metadata.get("lifecycle_status")
    workspace_exists = metadata.get("workspace_exists") is not False
    merge_block_reason = _coerce_merge_block_reason(metadata.get("merge_block_reason"))
    lifecycle_status = (
        WorkspaceLifecycleStatus(lifecycle_raw)
        if isinstance(lifecycle_raw, str)
        and lifecycle_raw in {status.value for status in WorkspaceLifecycleStatus}
        else None
    )
    recovery_action = WorkspaceRecoveryAction.NONE
    recovery_state = WorkspaceRecoveryState.FINALIZED
    retry_safe = False
    cleanup_safe = False
    manual_resolution_required = False
    terminal = False

    if lifecycle_status == WorkspaceLifecycleStatus.ACTIVE:
        recovery_action = WorkspaceRecoveryAction.OPEN
        recovery_state = WorkspaceRecoveryState.LIVE
    elif lifecycle_status == WorkspaceLifecycleStatus.RETAINED:
        recovery_action = WorkspaceRecoveryAction.RETRY
        recovery_state = WorkspaceRecoveryState.RETRYABLE
        retry_safe = True
    elif lifecycle_status == WorkspaceLifecycleStatus.MERGE_BLOCKED:
        if merge_block_reason in RETRYABLE_MERGE_BLOCK_REASONS:
            recovery_action = WorkspaceRecoveryAction.RETRY
            recovery_state = WorkspaceRecoveryState.RETRYABLE
            retry_safe = True
        else:
            recovery_action = WorkspaceRecoveryAction.MANUAL_RESOLUTION
            recovery_state = WorkspaceRecoveryState.MANUAL_INTERVENTION
            manual_resolution_required = True
    elif lifecycle_status == WorkspaceLifecycleStatus.MERGED:
        recovery_action = WorkspaceRecoveryAction.CLEANUP
        recovery_state = WorkspaceRecoveryState.CLEANUP_READY
        cleanup_safe = True
    elif lifecycle_status == WorkspaceLifecycleStatus.CLEANED:
        terminal = True
    elif workspace_exists:
        recovery_state = WorkspaceRecoveryState.LIVE

    return {
        "recovery_action": recovery_action.value,
        "recovery_state": recovery_state.value,
        "openable": workspace_exists,
        "retry_safe": retry_safe,
        "cleanup_safe": cleanup_safe,
        "manual_resolution_required": manual_resolution_required,
        "terminal": terminal,
    }


def _workspace_tombstone_path(workspace_root: Path) -> Path:
    return workspace_root.parent / f"{workspace_root.name}{WORKSPACE_TOMBSTONE_SUFFIX}"


def _coerce_merge_block_reason(value: object) -> WorkspaceMergeBlockReason | None:
    if not isinstance(value, str):
        return None
    if value not in {reason.value for reason in WorkspaceMergeBlockReason}:
        return None
    return WorkspaceMergeBlockReason(value)


def _remove_workspace_tombstone(workspace_root: Path) -> None:
    tombstone_path = _workspace_tombstone_path(workspace_root)
    if tombstone_path.exists():
        tombstone_path.unlink()


def _string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _normalize_workspace_paths(paths: tuple[str, ...]) -> tuple[str, ...]:
    normalized: list[str] = []
    for raw_path in paths:
        stripped = raw_path.strip()
        if not stripped:
            continue
        normalized.append(stripped)
    return tuple(dict.fromkeys(normalized))


def _build_workspace_visible_paths(
    *,
    project_root: Path,
    owned_paths: tuple[str, ...],
    readable_paths: tuple[str, ...],
    docs: tuple[str, ...],
    tests: tuple[str, ...],
) -> tuple[str, ...]:
    visible = _normalize_workspace_paths(
        (
            *owned_paths,
            *readable_paths,
            *docs,
            *tests,
        )
    )
    visible = _expand_internal_python_dependencies(
        project_root=project_root,
        visible_paths=visible,
    )
    runtime_files = tuple(
        filename for filename in ROOT_RUNTIME_FILES if (project_root / filename).is_file()
    )
    return _normalize_workspace_paths((*visible, *runtime_files))


def _expand_internal_python_dependencies(
    *,
    project_root: Path,
    visible_paths: tuple[str, ...],
) -> tuple[str, ...]:
    expanded = list(_normalize_workspace_paths(visible_paths))
    seen_files: set[Path] = set()

    while True:
        discovered: list[str] = []
        for python_file in _iter_visible_python_files(
            project_root=project_root,
            visible_paths=tuple(expanded),
        ):
            if python_file in seen_files:
                continue
            seen_files.add(python_file)
            for dependency_path in _extract_internal_dependency_paths(
                project_root=project_root,
                python_file=python_file,
            ):
                if dependency_path not in expanded and dependency_path not in discovered:
                    discovered.append(dependency_path)
        if not discovered:
            break
        expanded.extend(discovered)

    return _normalize_workspace_paths(tuple(expanded))


def _iter_visible_python_files(
    *,
    project_root: Path,
    visible_paths: tuple[str, ...],
) -> tuple[Path, ...]:
    python_files: list[Path] = []
    for visible_path in visible_paths:
        normalized_path = visible_path.rstrip("/")
        if not normalized_path:
            continue
        source_path = project_root / normalized_path
        if source_path.is_file():
            if source_path.suffix == ".py":
                python_files.append(source_path)
            continue
        if not source_path.is_dir():
            continue
        for candidate in source_path.rglob("*.py"):
            if candidate.is_file() and not _is_ignored_path(candidate.relative_to(source_path)):
                python_files.append(candidate)
    return tuple(dict.fromkeys(python_files))


def _extract_internal_dependency_paths(
    *,
    project_root: Path,
    python_file: Path,
) -> tuple[str, ...]:
    try:
        module = ast.parse(python_file.read_text(encoding="utf-8"), filename=str(python_file))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return ()

    current_module_parts = _python_module_parts(project_root=project_root, python_file=python_file)
    current_package_parts = _python_package_parts(
        current_module_parts=current_module_parts,
        python_file=python_file,
    )
    dependencies: list[str] = []

    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            for alias in node.names:
                dependency_path = _resolve_internal_module_visible_path(
                    project_root=project_root,
                    module_parts=tuple(part for part in alias.name.split(".") if part),
                )
                if dependency_path and dependency_path not in dependencies:
                    dependencies.append(dependency_path)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue

        base_module_parts = _resolve_import_from_module_parts(
            current_package_parts=current_package_parts,
            level=node.level,
            module_name=node.module,
        )
        if base_module_parts:
            dependency_path = _resolve_internal_module_visible_path(
                project_root=project_root,
                module_parts=base_module_parts,
            )
            if dependency_path and dependency_path not in dependencies:
                dependencies.append(dependency_path)
        for alias in node.names:
            if alias.name == "*":
                continue
            alias_parts = tuple(part for part in alias.name.split(".") if part)
            candidate_parts = (*base_module_parts, *alias_parts)
            dependency_path = _resolve_internal_module_visible_path(
                project_root=project_root,
                module_parts=candidate_parts,
            )
            if dependency_path and dependency_path not in dependencies:
                dependencies.append(dependency_path)

    return tuple(dependencies)


def _python_module_parts(*, project_root: Path, python_file: Path) -> tuple[str, ...]:
    try:
        relative_parts = python_file.relative_to(project_root).parts
    except ValueError:
        return ()
    if not relative_parts:
        return ()

    module_parts = list(relative_parts)
    if module_parts[0] == "src" and len(module_parts) > 1:
        module_parts = module_parts[1:]
    filename = module_parts[-1]
    if filename == "__init__.py":
        return tuple(module_parts[:-1])
    if filename.endswith(".py"):
        module_parts[-1] = filename[:-3]
        return tuple(module_parts)
    return ()


def _python_package_parts(
    *,
    current_module_parts: tuple[str, ...],
    python_file: Path,
) -> tuple[str, ...]:
    if not current_module_parts:
        return ()
    if python_file.name == "__init__.py":
        return current_module_parts
    return current_module_parts[:-1]


def _resolve_import_from_module_parts(
    *,
    current_package_parts: tuple[str, ...],
    level: int,
    module_name: str | None,
) -> tuple[str, ...]:
    if level <= 0:
        return tuple(part for part in (module_name or "").split(".") if part)

    if not current_package_parts:
        return ()

    base_length = len(current_package_parts) - (level - 1)
    if base_length < 0:
        return ()
    relative_parts = current_package_parts[:base_length]
    if not module_name:
        return relative_parts
    return (*relative_parts, *tuple(part for part in module_name.split(".") if part))


def _resolve_internal_module_visible_path(
    *,
    project_root: Path,
    module_parts: tuple[str, ...],
) -> str | None:
    if not module_parts:
        return None

    search_roots = (
        project_root / "src",
        project_root,
    )
    for root in search_roots:
        module_dir = root.joinpath(*module_parts)
        package_init = module_dir / "__init__.py"
        if package_init.is_file():
            return _module_visible_path(project_root=project_root, module_path=module_dir)
        module_file = root.joinpath(*module_parts[:-1], f"{module_parts[-1]}.py")
        if module_file.is_file():
            return _module_visible_path(project_root=project_root, module_path=module_file)
    return None


def _module_visible_path(*, project_root: Path, module_path: Path) -> str:
    relative_path = module_path.relative_to(project_root)
    relative_parts = relative_path.parts
    if relative_parts[:2] == ("src", "codemesh"):
        if len(relative_parts) >= 3 and relative_parts[2] != "__init__.py":
            return Path("src", "codemesh", relative_parts[2]).as_posix() + "/"
    if module_path.is_dir():
        return relative_path.as_posix().rstrip("/") + "/"
    return relative_path.as_posix()


def _copy_workspace_scope(
    *,
    project_root: Path,
    workspace_root: Path,
    visible_paths: tuple[str, ...],
) -> None:
    workspace_root.mkdir(parents=True, exist_ok=True)
    for visible_path in visible_paths:
        normalized_path = visible_path.rstrip("/")
        if not normalized_path:
            continue
        source_path = project_root / normalized_path
        target_path = workspace_root / normalized_path
        if not source_path.exists():
            continue
        if source_path.is_dir():
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                source_path,
                target_path,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(*IGNORED_WORKSPACE_NAMES),
            )
            continue
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target_path)


def is_git_repository(project_root: str | Path) -> bool:
    try:
        completed = _run_git_command(
            Path(project_root).expanduser().resolve(),
            "rev-parse",
            "--show-toplevel",
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return bool(completed.stdout.strip())


def _is_ignored_path(path: Path) -> bool:
    return any(part in IGNORED_WORKSPACE_NAMES for part in path.parts)


def _path_is_within_owned_scope(path: str, owned_paths: tuple[str, ...]) -> bool:
    normalized = path.rstrip("/")
    for owned_path in owned_paths:
        candidate = owned_path.rstrip("/")
        if not candidate:
            continue
        if normalized == candidate or normalized.startswith(f"{candidate}/"):
            return True
    return False


def _collect_workspace_changes(workspace_root: Path) -> tuple[str, ...]:
    completed = _run_git_command(workspace_root, "status", "--short")
    changed_paths: list[str] = []
    for line in completed.stdout.splitlines():
        if len(line) < 4:
            continue
        raw_path = line[3:]
        normalized = raw_path.split(" -> ")[-1].strip()
        if normalized:
            changed_paths.append(normalized)
    return tuple(dict.fromkeys(changed_paths))


def _git_name_only(root: Path, *args: str) -> tuple[str, ...]:
    completed = _run_git_command(root, *args)
    return tuple(
        line.strip()
        for line in completed.stdout.splitlines()
        if line.strip()
    )


def _prepare_git_worktree(
    *,
    project_root: Path,
    workspace_path: Path,
    target_branch: str | None,
    branch_name: str | None,
    visible_paths: tuple[str, ...],
) -> tuple[WorkspaceMode, str | None]:
    git_ref = target_branch or "HEAD"
    try:
        _run_git_command(project_root, "worktree", "add", "--detach", str(workspace_path), git_ref)
        if branch_name:
            _run_git_command(workspace_path, "switch", "-c", branch_name)
        _apply_sparse_checkout(
            workspace_root=workspace_path,
            visible_paths=visible_paths,
        )
    except (OSError, subprocess.CalledProcessError):
        _remove_git_worktree(
            project_root=project_root,
            workspace_root=workspace_path,
        )
        if branch_name:
            _delete_git_branch(
                project_root=project_root,
                branch_name=branch_name,
            )
        if workspace_path.exists():
            shutil.rmtree(workspace_path)
        return WorkspaceMode.COPY, None
    return WorkspaceMode.GIT_WORKTREE, git_ref


def _apply_sparse_checkout(
    *,
    workspace_root: Path,
    visible_paths: tuple[str, ...],
) -> None:
    normalized_paths = _normalize_workspace_paths(visible_paths)
    if not normalized_paths:
        return
    _run_git_command(workspace_root, "sparse-checkout", "init", "--no-cone")
    _run_git_command(
        workspace_root,
        "sparse-checkout",
        "set",
        "--no-cone",
        *normalized_paths,
    )


def _remove_git_worktree(*, project_root: Path, workspace_root: Path) -> None:
    try:
        _run_git_command(project_root, "worktree", "remove", "--force", str(workspace_root))
    except (OSError, subprocess.CalledProcessError):
        pass


def _delete_git_branch(*, project_root: Path, branch_name: str) -> None:
    try:
        _run_git_command(project_root, "branch", "-D", branch_name)
    except (OSError, subprocess.CalledProcessError):
        pass


def _run_git_command(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ("git", "-C", str(root), *args),
        text=True,
        capture_output=True,
        check=True,
    )


__all__ = [
    "IGNORED_WORKSPACE_NAMES",
    "is_git_repository",
    "mark_task_workspace",
    "read_task_workspace_record",
    "WorkspaceRecoveryAction",
    "WorkspaceRecoveryState",
    "WorkspaceLifecycleStatus",
    "WorkspaceMode",
    "WORKSPACE_METADATA_FILENAME",
    "WORKSPACE_TOMBSTONE_SUFFIX",
    "cleanup_task_workspace",
    "execute_workspace_recovery_action",
    "merge_task_workspace",
    "prepare_task_workspace",
    "WorkspaceRecoveryCommand",
    "WorkspaceRecoveryError",
    "WorkspaceMergeConflictError",
]
