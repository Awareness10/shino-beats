from __future__ import annotations

import tomllib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import bot
from bot import cli
from bot.config import Settings


@pytest.fixture
def settings():
    return Settings("tok", None, None, None)


@pytest.fixture
def patched(settings):
    with (
        patch("bot.cli.load_settings", return_value=settings),
        patch("bot.cli.set_ytdl_cache_dir"),
        patch("bot.cli.user_cache_dir", return_value=Path("cache-test-unused")),
        patch("bot.cli.Path.mkdir"),
        patch("bot.cli.find_ffmpeg", return_value="/usr/bin/ffmpeg") as ff,
        patch("bot.cli.load_opus", return_value="libopus") as op,
        patch("bot.cli._ffmpeg_works", return_value=True),
    ):
        yield ff, op


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0
    assert bot.__version__ in capsys.readouterr().out


def test_help(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for flag in (
        "--config",
        "--env-file",
        "--log-level",
        "--ffmpeg",
        "--opus",
        "--no-uvloop",
        "--check",
        "--online",
        "--version",
    ):
        assert flag in out


def test_version_matches_pyproject():
    data = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text("utf-8"))
    assert data["project"]["version"] == bot.__version__


def test_missing_config_exit_2(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    assert cli.main(["--check", "--config", str(tmp_path / "nope.json")]) == 2
    assert "error:" in capsys.readouterr().err


def test_check_ok(patched, capsys):
    assert cli.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert out.count("[OK]") == 4 and "[FAIL]" not in out
    assert out.isascii()


def test_check_command_ffmpeg_missing(patched, capsys):
    patched[0].return_value = None
    assert cli.main(["check"]) == 1
    assert "[FAIL] ffmpeg" in capsys.readouterr().out


def test_run_without_ffmpeg_exits_1(patched):
    patched[0].return_value = None
    assert cli.main([]) == 1


def test_run_starts_and_closes_bot(patched):
    fake_bot = MagicMock()
    fake_bot.start = AsyncMock()
    fake_bot.close = AsyncMock()
    with (
        patch("bot.cli.discord.Bot", return_value=fake_bot),
        patch("bot.cli.install_signal_handlers"),
        patch("bot.cli.loop_factory", return_value=None) as lf,
    ):
        assert cli.main(["--no-uvloop"]) == 0
    lf.assert_called_once_with(False)
    fake_bot.start.assert_awaited_once_with("tok")
    fake_bot.close.assert_awaited_once()
    fake_bot.add_cog.assert_called_once()


def test_run_login_failure(patched):
    import discord

    fake_bot = MagicMock()
    fake_bot.start = AsyncMock(side_effect=discord.LoginFailure("bad"))
    fake_bot.close = AsyncMock()
    with (
        patch("bot.cli.discord.Bot", return_value=fake_bot),
        patch("bot.cli.install_signal_handlers"),
    ):
        assert cli.main([]) == 1
    fake_bot.close.assert_awaited_once()


def test_serve_binds_real_bot_to_running_loop(settings):
    """Real discord.Bot (no fake): it must live on the loop that is actually running."""
    import asyncio

    import discord

    seen = {}

    async def fake_start(self, token, *args, **kwargs):
        seen["loop_ok"] = self.loop is asyncio.get_running_loop()
        seen["http_ok"] = self.http.loop is asyncio.get_running_loop()
        seen["state_ok"] = self._connection.loop is asyncio.get_running_loop()

    async def fake_close(self):
        self._closed = True

    with (
        patch.object(discord.Bot, "start", fake_start),
        patch.object(discord.Bot, "close", fake_close),
        patch("bot.cli.install_signal_handlers", return_value=lambda: None),
    ):
        asyncio.run(cli._serve(settings, "ffmpeg", None))

    assert seen == {"loop_ok": True, "http_ok": True, "state_ok": True}
