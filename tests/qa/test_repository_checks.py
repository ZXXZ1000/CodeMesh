from __future__ import annotations

from pathlib import Path

from codemesh.qa import CheckStatus, QAStatus, RepositoryCheckConfig, RepositoryCheckService


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_repository_checks_detect_duplicate_test_basenames(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    left = _write(tmp_path / "tests" / "a" / "test_service.py", "def test_a():\n    assert True\n")
    right = _write(tmp_path / "tests" / "b" / "test_service.py", "def test_b():\n    assert True\n")

    result = service.check_unique_test_basenames((left, right))

    assert result.status == CheckStatus.FAIL
    assert "duplicate test basenames" in result.detail


def test_repository_checks_treat_untouched_duplicate_test_basenames_as_baseline_debt(
    tmp_path: Path,
) -> None:
    service = RepositoryCheckService()
    left = _write(tmp_path / "tests" / "a" / "test_service.py", "def test_a():\n    assert True\n")
    right = _write(tmp_path / "tests" / "b" / "test_service.py", "def test_b():\n    assert True\n")
    touched = _write(
        tmp_path / "tests" / "c" / "test_unique.py",
        "def test_c():\n    assert True\n",
    )

    result = service.check_unique_test_basenames(
        (left, right, touched),
        touched_test_files=(touched,),
    )

    assert result.status == CheckStatus.PASS
    assert "baseline debt outside touched scope" in result.detail


def test_repository_checks_detect_sys_path_usage(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    clean = _write(tmp_path / "src" / "good.py", "VALUE = 1\n")
    offender = _write(tmp_path / "src" / "bad.py", "import sys\nsys.path.append('x')\n")

    result = service.check_no_syspath_injection((clean, offender))

    assert result.status == CheckStatus.FAIL
    assert "bad.py" in result.detail


def test_repository_checks_require_all_exports(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    good = _write(tmp_path / "src" / "good" / "__init__.py", "__all__ = ['x']\n")
    bad = _write(tmp_path / "src" / "bad" / "__init__.py", "VALUE = 1\n")

    result = service.check_public_init_exports((good, bad))

    assert result.status == CheckStatus.FAIL
    assert "bad/__init__.py" in result.detail


def test_repository_checks_aggregate_all_results(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    test_file = _write(tmp_path / "tests" / "test_alpha.py", "def test_alpha():\n    assert True\n")
    source_file = _write(tmp_path / "src" / "module.py", "VALUE = 1\n")
    init_file = _write(tmp_path / "src" / "pkg" / "__init__.py", "__all__ = ['VALUE']\n")

    results = service.run_repository_checks(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
    )

    assert len(results) == 5
    assert all(result.status == CheckStatus.PASS for result in results)


def test_repository_checks_detect_python_file_length_limit(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    oversized = _write(
        tmp_path / "src" / "module.py",
        "\n".join("VALUE = 1" for _ in range(4)) + "\n",
    )

    result = service.check_python_file_line_limit((oversized,), max_lines=3)

    assert result.status == CheckStatus.FAIL
    assert "exceeded 3 lines" in result.detail


def test_repository_checks_treat_untouched_line_limit_debt_as_baseline_note(
    tmp_path: Path,
) -> None:
    service = RepositoryCheckService()
    oversized = _write(
        tmp_path / "src" / "module.py",
        "\n".join("VALUE = 1" for _ in range(4)) + "\n",
    )
    touched = _write(tmp_path / "src" / "small.py", "VALUE = 1\n")

    result = service.check_python_file_line_limit(
        (oversized, touched),
        max_lines=3,
        touched_python_files=(),
    )

    assert result.status == CheckStatus.PASS
    assert "baseline debt outside touched scope" in result.detail


def test_repository_checks_fail_when_touched_file_exceeds_line_limit(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    oversized = _write(
        tmp_path / "src" / "module.py",
        "\n".join("VALUE = 1" for _ in range(4)) + "\n",
    )

    result = service.check_python_file_line_limit(
        (oversized,),
        max_lines=3,
        touched_python_files=(oversized,),
    )

    assert result.status == CheckStatus.FAIL
    assert "module.py" in result.detail


def test_repository_checks_detect_domain_purity_violations(tmp_path: Path) -> None:
    service = RepositoryCheckService()
    pure = _write(tmp_path / "src" / "orders" / "domain" / "entity.py", "VALUE = 1\n")
    impure = _write(
        tmp_path / "src" / "orders" / "domain" / "service.py",
        "import requests\nVALUE = 1\n",
    )

    result = service.check_domain_purity((pure, impure))

    assert result.status == CheckStatus.FAIL
    assert "service.py" in result.detail


def test_repository_checks_evaluate_repository_returns_structured_report(tmp_path: Path) -> None:
    service = RepositoryCheckService(
        RepositoryCheckConfig(
            max_python_file_lines=10,
            domain_path_markers=("domain",),
            forbidden_domain_imports=("requests",),
        )
    )
    test_file = _write(tmp_path / "tests" / "test_alpha.py", "def test_alpha():\n    assert True\n")
    source_file = _write(tmp_path / "src" / "pkg" / "domain" / "model.py", "VALUE = 1\n")
    init_file = _write(tmp_path / "src" / "pkg" / "__init__.py", "__all__ = ['VALUE']\n")

    report = service.evaluate_repository(
        test_files=(test_file,),
        python_files=(source_file,),
        init_files=(init_file,),
    )

    assert report.status == QAStatus.PASS
    assert len(report.checks) == 5
    assert report.config.max_python_file_lines == 10
    assert "passed" in report.summary
