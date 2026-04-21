from __future__ import annotations

from pathlib import Path

from codemesh.shared.infra import codex_runtime_environment


def test_codex_runtime_environment_copies_seed_files(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    source_codex_home = fake_home / ".codex"
    source_codex_home.mkdir(parents=True)
    source_auth = source_codex_home / "auth.json"
    source_config = source_codex_home / "config.toml"
    source_auth.write_text('{"token":"seed"}\n', encoding="utf-8")
    source_config.write_text('[projects."/seed"]\ntrust_level = "trusted"\n', encoding="utf-8")

    with codex_runtime_environment({"HOME": str(fake_home)}) as runtime:
        copied_auth = runtime.codex_home / "auth.json"
        copied_config = runtime.codex_home / "config.toml"
        expected_auth = source_auth.read_text(encoding="utf-8")
        expected_config = source_config.read_text(encoding="utf-8")
        updated_config = (
            '[projects."/seed"]\n'
            'trust_level = "trusted"\n'
            '[projects."/runtime"]\n'
            'trust_level = "trusted"\n'
        )

        assert runtime.cleanup_required is True
        assert runtime.env["CODEX_HOME"] == str(runtime.codex_home)
        assert copied_auth.read_text(encoding="utf-8") == expected_auth
        assert copied_config.read_text(encoding="utf-8") == expected_config
        assert not copied_auth.is_symlink()
        assert not copied_config.is_symlink()

        copied_config.write_text(updated_config, encoding="utf-8")

        assert source_config.read_text(encoding="utf-8") == expected_config

    assert not runtime.codex_home.exists()
