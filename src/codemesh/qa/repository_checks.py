from __future__ import annotations

import os
import re
import subprocess
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from codemesh.qa.models import (
    CheckResult,
    CheckStatus,
    QAError,
    QAStatus,
    RepositoryCheckConfig,
    RepositoryCommandCheck,
    RepositoryQAReport,
)


class RepositoryCheckService:
    def __init__(self, config: RepositoryCheckConfig | None = None) -> None:
        self._config = config or RepositoryCheckConfig()

    def check_unique_test_basenames(
        self,
        test_files: Iterable[Path],
        *,
        touched_test_files: Iterable[Path] | None = None,
    ) -> CheckResult:
        grouped: dict[str, list[str]] = defaultdict(list)
        normalized_touched = (
            None
            if touched_test_files is None
            else {
                Path(path).expanduser().resolve().as_posix()
                for path in touched_test_files
            }
        )
        for path in test_files:
            grouped[path.name].append(path.as_posix())

        touched_duplicates: dict[str, list[str]] = {}
        baseline_duplicates: dict[str, list[str]] = {}
        for basename, paths in grouped.items():
            if len(paths) <= 1:
                continue
            sorted_paths = sorted(paths)
            if normalized_touched is None:
                touched_duplicates[basename] = sorted_paths
                continue
            if any(
                Path(path).expanduser().resolve().as_posix() in normalized_touched
                for path in sorted_paths
            ):
                touched_duplicates[basename] = sorted_paths
            else:
                baseline_duplicates[basename] = sorted_paths

        if touched_duplicates:
            detail = "; ".join(
                f"{basename}: {', '.join(paths)}"
                for basename, paths in sorted(touched_duplicates.items())
            )
            return CheckResult(
                name="test_module_uniqueness",
                status=CheckStatus.FAIL,
                detail=f"duplicate test basenames detected: {detail}",
            )

        if baseline_duplicates:
            detail = "; ".join(
                f"{basename}: {', '.join(paths)}"
                for basename, paths in sorted(baseline_duplicates.items())
            )
            return CheckResult(
                name="test_module_uniqueness",
                status=CheckStatus.PASS,
                detail=(
                    "touched test basenames stayed unique; baseline debt outside touched scope: "
                    f"{detail}"
                ),
            )

        return CheckResult(
            name="test_module_uniqueness",
            status=CheckStatus.PASS,
            detail="all test file basenames are unique",
        )

    def check_no_syspath_injection(self, python_files: Iterable[Path]) -> CheckResult:
        mutation_pattern = re.compile(
            r"\bsys\.path\s*(?:=|\[|\.append\s*\(|\.insert\s*\(|\.extend\s*\()"
        )
        offenders: list[str] = []
        for path in python_files:
            text = path.read_text(encoding="utf-8")
            if mutation_pattern.search(text):
                offenders.append(path.as_posix())

        if offenders:
            return CheckResult(
                name="no_syspath_injection",
                status=CheckStatus.FAIL,
                detail=f"sys.path usage detected in: {', '.join(sorted(offenders))}",
            )

        return CheckResult(
            name="no_syspath_injection",
            status=CheckStatus.PASS,
            detail="no sys.path mutation detected",
        )

    def check_public_init_exports(self, init_files: Iterable[Path]) -> CheckResult:
        missing_exports: list[str] = []
        for path in init_files:
            text = path.read_text(encoding="utf-8")
            if "__all__" not in text:
                missing_exports.append(path.as_posix())

        if missing_exports:
            return CheckResult(
                name="init_exports_check",
                status=CheckStatus.FAIL,
                detail=f"__all__ missing from: {', '.join(sorted(missing_exports))}",
            )

        return CheckResult(
            name="init_exports_check",
            status=CheckStatus.PASS,
            detail="all public __init__.py modules define __all__",
        )

    def check_python_file_line_limit(
        self,
        python_files: Iterable[Path],
        *,
        max_lines: int | None = None,
        touched_python_files: Iterable[Path] | None = None,
    ) -> CheckResult:
        effective_limit = max_lines or self._config.max_python_file_lines
        normalized_touched = (
            None
            if touched_python_files is None
            else {
                Path(path).expanduser().resolve().as_posix()
                for path in touched_python_files
            }
        )
        touched_offenders: list[str] = []
        baseline_offenders: list[str] = []
        for path in python_files:
            normalized_path = path.expanduser().resolve().as_posix()
            line_count = len(path.read_text(encoding="utf-8").splitlines())
            if line_count > effective_limit:
                offender = f"{path.as_posix()} ({line_count} lines)"
                if normalized_touched is None or normalized_path in normalized_touched:
                    touched_offenders.append(offender)
                else:
                    baseline_offenders.append(offender)

        if touched_offenders:
            return CheckResult(
                name="python_file_line_limit",
                status=CheckStatus.FAIL,
                detail=(
                    f"python files exceeded {effective_limit} lines: "
                    + ", ".join(sorted(touched_offenders))
                ),
            )

        if baseline_offenders:
            return CheckResult(
                name="python_file_line_limit",
                status=CheckStatus.PASS,
                detail=(
                    "touched python files stayed within the "
                    f"{effective_limit}-line limit; baseline debt outside touched scope: "
                    + ", ".join(sorted(baseline_offenders))
                ),
            )

        return CheckResult(
            name="python_file_line_limit",
            status=CheckStatus.PASS,
            detail=f"all python files are within the {effective_limit}-line limit",
        )

    def check_domain_purity(
        self,
        python_files: Iterable[Path],
        *,
        domain_path_markers: tuple[str, ...] | None = None,
        forbidden_imports: tuple[str, ...] | None = None,
    ) -> CheckResult:
        effective_markers = domain_path_markers or self._config.domain_path_markers
        effective_forbidden = forbidden_imports or self._config.forbidden_domain_imports
        offenders: list[str] = []

        for path in python_files:
            normalized_parts = {part.lower() for part in path.parts}
            if not any(marker.lower() in normalized_parts for marker in effective_markers):
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                normalized_line = line.strip().lower()
                if not normalized_line.startswith(("import ", "from ")):
                    continue
                if any(token.lower() in normalized_line for token in effective_forbidden):
                    offenders.append(path.as_posix())
                    break

        if offenders:
            return CheckResult(
                name="domain_purity",
                status=CheckStatus.FAIL,
                detail=(
                    "domain files imported infrastructure dependencies: "
                    + ", ".join(sorted(offenders))
                ),
            )

        return CheckResult(
            name="domain_purity",
            status=CheckStatus.PASS,
            detail="domain files stayed free of configured infrastructure imports",
        )

    def check_command(
        self,
        command_check: RepositoryCommandCheck,
        *,
        working_directory: Path,
    ) -> CheckResult:
        try:
            completed = subprocess.run(
                command_check.command,
                cwd=working_directory,
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as exc:
            return CheckResult(
                name=command_check.name,
                status=CheckStatus.BLOCKED,
                detail=f"command check could not start: {exc}",
                command=command_check.command,
                stderr=str(exc),
            )

        stdout = completed.stdout.strip() or None
        stderr = completed.stderr.strip() or None
        if completed.returncode == 0:
            return CheckResult(
                name=command_check.name,
                status=CheckStatus.PASS,
                detail="command check passed",
                command=command_check.command,
                exit_code=completed.returncode,
                stdout=stdout,
                stderr=stderr,
            )
        return CheckResult(
            name=command_check.name,
            status=CheckStatus.FAIL,
            detail=f"command check failed with exit code {completed.returncode}",
            command=command_check.command,
            exit_code=completed.returncode,
            stdout=stdout,
            stderr=stderr,
        )

    def evaluate_repository(
        self,
        *,
        test_files: Iterable[Path],
        python_files: Iterable[Path],
        init_files: Iterable[Path],
        config: RepositoryCheckConfig | None = None,
        touched_python_files: Iterable[Path] | None = None,
    ) -> RepositoryQAReport:
        effective_config = config or self._config
        working_directory = self._resolve_command_working_directory(
            config=effective_config,
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
        )
        checks = self._build_checks(
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
            config=effective_config,
            working_directory=working_directory,
            touched_python_files=touched_python_files,
        )
        status = self._derive_report_status(checks)
        passed = sum(1 for check in checks if check.status == CheckStatus.PASS)
        blocked = sum(1 for check in checks if check.status == CheckStatus.BLOCKED)
        summary = (
            f"repository checks passed ({passed}/{len(checks)})"
            if status == QAStatus.PASS
            else (
                f"repository checks blocked ({blocked}/{len(checks)} blocked)"
                if status == QAStatus.BLOCKED
                else f"repository checks failed ({passed}/{len(checks)} passed)"
            )
        )
        return RepositoryQAReport(
            status=status,
            summary=summary,
            checks=checks,
            config=effective_config,
        )

    def run_repository_checks(
        self,
        *,
        test_files: Iterable[Path],
        python_files: Iterable[Path],
        init_files: Iterable[Path],
    ) -> tuple[CheckResult, ...]:
        return self.evaluate_repository(
            test_files=test_files,
            python_files=python_files,
            init_files=init_files,
        ).checks

    def _build_checks(
        self,
        *,
        test_files: Iterable[Path],
        python_files: Iterable[Path],
        init_files: Iterable[Path],
        config: RepositoryCheckConfig,
        working_directory: Path,
        touched_python_files: Iterable[Path] | None,
    ) -> tuple[CheckResult, ...]:
        test_files_tuple = tuple(test_files)
        python_files_tuple = tuple(python_files)
        init_files_tuple = tuple(init_files)
        if not init_files_tuple:
            raise QAError("repository checks require at least one __init__.py target")

        return (
            self.check_unique_test_basenames(
                test_files_tuple,
                touched_test_files=touched_python_files,
            ),
            self.check_no_syspath_injection(python_files_tuple),
            self.check_public_init_exports(init_files_tuple),
            self.check_python_file_line_limit(
                python_files_tuple,
                max_lines=config.max_python_file_lines,
                touched_python_files=touched_python_files,
            ),
            self.check_domain_purity(
                python_files_tuple,
                domain_path_markers=config.domain_path_markers,
                forbidden_imports=config.forbidden_domain_imports,
            ),
            *tuple(
                self.check_command(
                    command_check,
                    working_directory=working_directory,
                )
                for command_check in config.command_checks
            ),
        )

    def _derive_report_status(self, checks: tuple[CheckResult, ...]) -> QAStatus:
        if any(check.status == CheckStatus.FAIL for check in checks):
            return QAStatus.FAIL
        if any(check.status == CheckStatus.BLOCKED for check in checks):
            return QAStatus.BLOCKED
        return QAStatus.PASS

    def _resolve_command_working_directory(
        self,
        *,
        config: RepositoryCheckConfig,
        test_files: Iterable[Path],
        python_files: Iterable[Path],
        init_files: Iterable[Path],
    ) -> Path:
        if config.command_working_directory is not None:
            return Path(config.command_working_directory).expanduser().resolve()
        roots = [
            *tuple(Path(path).expanduser().resolve() for path in test_files),
            *tuple(Path(path).expanduser().resolve() for path in python_files),
            *tuple(Path(path).expanduser().resolve() for path in init_files),
        ]
        if not roots:
            return Path.cwd().resolve()
        return Path(os.path.commonpath([path.parent for path in roots])).resolve()
