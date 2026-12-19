from __future__ import annotations

import json
from pathlib import Path

import pytest

from bot import config
from bot.config import find_config, load_env_file, load_settings
from bot.errors import ConfigError


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    """Empty cwd, no env config, no legacy/user config files."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("SHINO_BEATS_CONFIG", raising=False)
    monkeypatch.setattr(config, "__file__", str(tmp_path / "repo" / "bot" / "config.py"))
    monkeypatch.setattr(config, "_user_config_file", lambda: tmp_path / "user" / "bot_config.json")
    return tmp_path


def _write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class TestFindConfig:
    def test_none_when_nothing(self):
        assert find_config(None) is None

    def test_explicit_wins(self, isolate, monkeypatch):
        _write(Path.cwd() / "bot_config.json", {"token": "cwd"})
        explicit = isolate / "x.json"
        assert find_config(explicit) == explicit

    def test_env_beats_cwd(self, isolate, monkeypatch):
        _write(Path.cwd() / "bot_config.json", {"token": "cwd"})
        envp = _write(isolate / "env.json", {"token": "env"})
        monkeypatch.setenv("SHINO_BEATS_CONFIG", str(envp))
        assert find_config(None) == envp

    def test_cwd_beats_legacy_and_user(self, isolate):
        cwd_cfg = _write(Path.cwd() / "bot_config.json", {})
        _write(isolate / "repo" / "bot_config.json", {})
        _write(isolate / "user" / "bot_config.json", {})
        assert find_config(None) == cwd_cfg

    def test_legacy_beats_user(self, isolate):
        legacy = _write(isolate / "repo" / "bot_config.json", {})
        _write(isolate / "user" / "bot_config.json", {})
        assert find_config(None) == legacy

    def test_user_dir_last(self, isolate):
        user = _write(isolate / "user" / "bot_config.json", {})
        assert find_config(None) == user


class TestLoadSettings:
    def test_reads_file(self, isolate):
        p = _write(
            isolate / "c.json",
            {"token": "tok", "spotify_client_id": "i", "spotify_client_secret": "s"},
        )
        s = load_settings(p, env={})
        assert (s.token, s.spotify_client_id, s.spotify_client_secret) == ("tok", "i", "s")
        assert s.config_path == p

    def test_env_overrides_file(self, isolate):
        p = _write(isolate / "c.json", {"token": "file", "spotify_client_id": "fi"})
        env = {"DISCORD_TOKEN": "env", "SPOTIFY_CLIENT_ID": "ei", "SPOTIFY_CLIENT_SECRET": "es"}
        s = load_settings(p, env=env)
        assert (s.token, s.spotify_client_id, s.spotify_client_secret) == ("env", "ei", "es")

    def test_env_only_no_file(self):
        s = load_settings(None, env={"DISCORD_TOKEN": "t"})
        assert s.token == "t" and s.config_path is None and s.spotify_client_id is None

    def test_missing_token(self, isolate):
        p = _write(isolate / "c.json", {"token": "  "})
        with pytest.raises(ConfigError, match="token"):
            load_settings(p, env={})

    def test_no_config_no_token(self):
        with pytest.raises(ConfigError, match="token"):
            load_settings(None, env={})

    def test_invalid_json_mentions_path_and_line(self, isolate):
        p = isolate / "bad.json"
        p.write_text('{\n "token": \n', encoding="utf-8")
        with pytest.raises(ConfigError) as ei:
            load_settings(p, env={"DISCORD_TOKEN": "t"})
        assert str(p) in str(ei.value) and "line" in str(ei.value)

    def test_unreadable_file(self, isolate):
        with pytest.raises(ConfigError, match="Cannot read"):
            load_settings(isolate / "nope.json", env={})

    def test_non_object_json(self, isolate):
        p = isolate / "list.json"
        p.write_text("[]", encoding="utf-8")
        with pytest.raises(ConfigError, match="JSON object"):
            load_settings(p, env={})


class TestLoadEnvFile:
    def _env(self, tmp_path, text: str, *, raw: bytes | None = None) -> Path:
        p = tmp_path / ".env"
        p.write_bytes(raw if raw is not None else text.encode("utf-8"))
        return p

    def test_parsing(self, tmp_path, monkeypatch):
        for k in ("A_K", "B_K", "C_K", "D_K", "E_K"):
            monkeypatch.delenv(k, raising=False)
        p = self._env(
            tmp_path,
            "# comment\n\nA_K=plain\nB_K=\"quoted # not comment\"\n"
            "C_K='single'\nexport D_K=exp\nE_K=val # trailing\nnoequals\n",
        )
        applied = load_env_file(p)
        assert applied == {
            "A_K": "plain",
            "B_K": "quoted # not comment",
            "C_K": "single",
            "D_K": "exp",
            "E_K": "val",
        }
        import os

        assert os.environ["A_K"] == "plain"
        for k in applied:
            monkeypatch.delenv(k)

    def test_no_override_by_default(self, tmp_path, monkeypatch):
        monkeypatch.setenv("KEEP_K", "orig")
        p = self._env(tmp_path, "KEEP_K=new\n")
        assert load_env_file(p) == {}
        import os

        assert os.environ["KEEP_K"] == "orig"

    def test_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("KEEP_K", "orig")
        p = self._env(tmp_path, "KEEP_K=new\n")
        assert load_env_file(p, override=True) == {"KEEP_K": "new"}
        import os

        assert os.environ["KEEP_K"] == "new"

    def test_bom_and_crlf(self, tmp_path, monkeypatch):
        monkeypatch.delenv("BOM_K", raising=False)
        p = self._env(tmp_path, "", raw=b"\xef\xbb\xbfBOM_K=v\r\nOTHER=1\r\n")
        monkeypatch.delenv("OTHER", raising=False)
        applied = load_env_file(p)
        assert applied["BOM_K"] == "v"
        monkeypatch.delenv("BOM_K")
        monkeypatch.delenv("OTHER")

    def test_missing_file(self, tmp_path):
        with pytest.raises(ConfigError):
            load_env_file(tmp_path / "missing.env")
