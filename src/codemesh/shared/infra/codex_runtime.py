from __future__ import annotations

import os
import shutil
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp

ENV_CODEX_HOME = "CODEX_HOME"
ENV_HOME = "HOME"
_RUNTIME_PREFIX = "codemesh-codex-home-"
_SEEDED_FILES = ("auth.json", "config.toml")


@dataclass(frozen=True)
class CodexRuntimeEnvironment:
    env: dict[str, str]
    codex_home: Path
    cleanup_required: bool


@contextmanager
def codex_runtime_environment(
    environment: Mapping[str, str] | None = None,
) -> Iterator[CodexRuntimeEnvironment]:
    merged = dict(os.environ)
    if environment is not None:
        merged.update(environment)

    configured_home = merged.get(ENV_CODEX_HOME, "").strip()
    if configured_home:
        codex_home = Path(configured_home).expanduser().resolve()
        codex_home.mkdir(parents=True, exist_ok=True)
        yield CodexRuntimeEnvironment(
            env=merged,
            codex_home=codex_home,
            cleanup_required=False,
        )
        return

    codex_home = Path(mkdtemp(prefix=_RUNTIME_PREFIX))
    _seed_codex_home(
        target_home=codex_home,
        source_home=_resolve_source_codex_home(merged),
    )
    merged[ENV_CODEX_HOME] = codex_home.as_posix()
    try:
        yield CodexRuntimeEnvironment(
            env=merged,
            codex_home=codex_home,
            cleanup_required=True,
        )
    finally:
        shutil.rmtree(codex_home, ignore_errors=True)


def _resolve_source_codex_home(environment: Mapping[str, str]) -> Path:
    configured_home = environment.get(ENV_CODEX_HOME, "").strip()
    if configured_home:
        return Path(configured_home).expanduser().resolve()
    home_root = environment.get(ENV_HOME, "").strip()
    if home_root:
        return (Path(home_root).expanduser().resolve() / ".codex").resolve()
    return (Path.home() / ".codex").resolve()


def _seed_codex_home(*, target_home: Path, source_home: Path) -> None:
    target_home.mkdir(parents=True, exist_ok=True)
    for filename in _SEEDED_FILES:
        source = source_home / filename
        if not source.exists():
            continue
        destination = target_home / filename
        # Codex will persist trusted-project state into config/auth files when it
        # enters a new workspace. These runtime seeds must therefore be isolated
        # copies, not symlinks back into the user's real CODEX_HOME.
        shutil.copy2(source, destination)
