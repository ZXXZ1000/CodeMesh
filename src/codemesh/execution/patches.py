from __future__ import annotations

from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path

from codemesh.execution.workspace import IGNORED_WORKSPACE_NAMES


@dataclass(frozen=True, slots=True)
class PatchSnapshot:
    changed_files: tuple[str, ...]
    is_empty: bool
    patch_path: Path


def write_task_patch(
    *,
    project_root: str | Path,
    workspace_root: str | Path,
    patch_root: str | Path,
    mission_id: str,
    task_id: str,
    tracked_paths: tuple[str, ...] | None = None,
) -> PatchSnapshot:
    resolved_project_root = Path(project_root).expanduser().resolve()
    resolved_workspace_root = Path(workspace_root).expanduser().resolve()
    resolved_patch_root = Path(patch_root).expanduser().resolve()
    patch_path = resolved_patch_root / mission_id / f"{task_id}.patch"
    patch_path.parent.mkdir(parents=True, exist_ok=True)

    changed_files, patch_text = _build_patch_text(
        source_root=resolved_project_root,
        target_root=resolved_workspace_root,
        tracked_paths=tracked_paths,
    )
    patch_path.write_text(patch_text, encoding="utf-8")
    return PatchSnapshot(
        changed_files=changed_files,
        is_empty=len(changed_files) == 0,
        patch_path=patch_path,
    )


def _build_patch_text(
    *,
    source_root: Path,
    target_root: Path,
    tracked_paths: tuple[str, ...] | None = None,
) -> tuple[tuple[str, ...], str]:
    relative_paths = sorted(
        _collect_relative_file_paths(
            source_root,
            target_root,
            tracked_paths=tracked_paths,
        )
    )
    changed_files: list[str] = []
    chunks: list[str] = []

    for relative_path in relative_paths:
        source_path = source_root / relative_path
        target_path = target_root / relative_path
        source_text = _read_text_or_none(source_path)
        target_text = _read_text_or_none(target_path)
        if source_text == target_text:
            continue

        changed_files.append(relative_path.as_posix())
        diff_lines = unified_diff(
            source_text.splitlines(keepends=True),
            target_text.splitlines(keepends=True),
            fromfile=str(source_path),
            tofile=str(target_path),
        )
        chunks.append("".join(diff_lines))

    return tuple(changed_files), "".join(chunks)


def _collect_relative_file_paths(
    source_root: Path,
    target_root: Path,
    *,
    tracked_paths: tuple[str, ...] | None = None,
) -> set[Path]:
    if tracked_paths:
        return _collect_tracked_relative_file_paths(
            source_root,
            target_root,
            tracked_paths=tracked_paths,
        )

    paths: set[Path] = set()
    for base_root in (source_root, target_root):
        if not base_root.exists():
            continue
        for path in base_root.rglob("*"):
            if not path.is_file():
                continue
            relative_path = path.relative_to(base_root)
            if _should_ignore(relative_path):
                continue
            paths.add(relative_path)
    return paths


def _collect_tracked_relative_file_paths(
    source_root: Path,
    target_root: Path,
    *,
    tracked_paths: tuple[str, ...],
) -> set[Path]:
    paths: set[Path] = set()
    for tracked_path in _normalize_tracked_paths(tracked_paths):
        relative_path = Path(tracked_path.rstrip("/"))
        if not relative_path.parts:
            continue
        for base_root in (source_root, target_root):
            candidate = base_root / relative_path
            if candidate.is_file():
                if not _should_ignore(relative_path):
                    paths.add(relative_path)
                continue
            if not candidate.exists() or not candidate.is_dir():
                continue
            for nested_path in candidate.rglob("*"):
                if not nested_path.is_file():
                    continue
                nested_relative_path = nested_path.relative_to(base_root)
                if _should_ignore(nested_relative_path):
                    continue
                paths.add(nested_relative_path)
    return paths


def _read_text_or_none(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ""


def _should_ignore(relative_path: Path) -> bool:
    return any(part in IGNORED_WORKSPACE_NAMES for part in relative_path.parts)


def _normalize_tracked_paths(paths: tuple[str, ...]) -> tuple[str, ...]:
    normalized: list[str] = []
    for raw_path in paths:
        stripped = raw_path.strip()
        if not stripped:
            continue
        normalized.append(stripped)
    return tuple(dict.fromkeys(normalized))


__all__ = ["PatchSnapshot", "write_task_patch"]
