from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bot import platform as plat


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k in (
        "APPDATA",
        "LOCALAPPDATA",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "FFMPEG_PATH",
        "OPUS_LIBRARY",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    return tmp_path


class TestDirs:
    def test_windows(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", str(env / "ap"))
        monkeypatch.setenv("LOCALAPPDATA", str(env / "lap"))
        assert plat.user_config_dir() == env / "ap" / "shino-beats"
        assert plat.user_cache_dir() == env / "lap" / "shino-beats" / "Cache"

    def test_mac(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "darwin")
        h = env / "home"
        assert plat.user_config_dir() == h / "Library" / "Application Support" / "shino-beats"
        assert plat.user_cache_dir() == h / "Library" / "Caches" / "shino-beats"

    def test_linux_defaults(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        assert plat.user_config_dir() == env / "home" / ".config" / "shino-beats"
        assert plat.user_cache_dir() == env / "home" / ".cache" / "shino-beats"

    def test_linux_xdg(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "freebsd14")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(env / "xc"))
        monkeypatch.setenv("XDG_CACHE_HOME", str(env / "xk"))
        assert plat.user_config_dir() == env / "xc" / "shino-beats"
        assert plat.user_cache_dir() == env / "xk" / "shino-beats"

    def test_home_fallback(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(
            Path, "home", classmethod(lambda cls: (_ for _ in ()).throw(RuntimeError()))
        )
        assert plat.user_config_dir() == Path(".shino-beats")


class TestFfmpeg:
    def test_explicit_file(self, env):
        f = env / "ff"
        f.write_text("x")
        assert plat.find_ffmpeg(str(f)) == str(f)

    def test_env(self, env, monkeypatch):
        f = env / "ffenv"
        f.write_text("x")
        monkeypatch.setenv("FFMPEG_PATH", str(f))
        assert plat.find_ffmpeg() == str(f)

    def test_explicit_beats_env(self, env, monkeypatch):
        a, b = env / "a", env / "b"
        a.write_text("x")
        b.write_text("x")
        monkeypatch.setenv("FFMPEG_PATH", str(b))
        assert plat.find_ffmpeg(str(a)) == str(a)

    def test_which(self, env):
        with patch("bot.platform.shutil.which", return_value="/usr/bin/ffmpeg"):
            assert plat.find_ffmpeg() == "/usr/bin/ffmpeg"

    def test_missing(self, env):
        with patch("bot.platform.shutil.which", return_value=None):
            assert plat.find_ffmpeg() is None
            assert plat.find_ffmpeg("/nonexistent/ffmpeg") is None


class TestOpus:
    def test_preloaded(self):
        with patch("bot.platform.discord.opus.is_loaded", return_value=True):
            assert plat.load_opus() == "preloaded"

    def _run(self, env, load):
        state = {"loaded": False}

        def fake_load(name):
            load(name)
            state["loaded"] = True

        with (
            patch("bot.platform.discord.opus.is_loaded", side_effect=lambda: state["loaded"]),
            patch("bot.platform.discord.opus.load_opus", side_effect=fake_load) as lo,
            patch("bot.platform.ctypes.util.find_library", return_value="found.so"),
        ):
            return plat.load_opus("explicit.so"), lo

    def test_explicit_first(self, env, monkeypatch):
        monkeypatch.setenv("OPUS_LIBRARY", "env.so")
        result, lo = self._run(env, lambda n: None)
        assert result == "explicit.so"
        assert lo.call_count == 1

    def test_order_falls_through(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setenv("OPUS_LIBRARY", "env.so")

        def load(name):
            if name != "found.so":
                raise OSError(name)

        result, lo = self._run(env, load)
        assert result == "found.so"
        assert [c.args[0] for c in lo.call_args_list] == ["explicit.so", "env.so", "found.so"]

    def test_none(self, env, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        with (
            patch("bot.platform.discord.opus.is_loaded", return_value=False),
            patch("bot.platform.discord.opus.load_opus", side_effect=OSError),
            patch("bot.platform.ctypes.util.find_library", return_value=None),
        ):
            assert plat.load_opus() is None

    def test_candidates_keys(self):
        assert set(plat.OPUS_CANDIDATES) == {"darwin", "linux", "freebsd", "openbsd", "netbsd"}


class TestLoopFactory:
    def test_disabled(self):
        assert plat.loop_factory(False) is None

    def test_windows(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        assert plat.loop_factory(True) is None

    def test_uvloop(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        fake = MagicMock()
        with patch("bot.platform.importlib.import_module", return_value=fake):
            assert plat.loop_factory(True) is fake.new_event_loop

    def test_uvloop_missing(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        with patch("bot.platform.importlib.import_module", side_effect=ImportError):
            assert plat.loop_factory(True) is None


class TestSignals:
    def test_win32_uses_signal_signal(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")
        loop = MagicMock(spec=asyncio.AbstractEventLoop)
        cb = MagicMock()
        with patch("bot.platform.signal.signal") as sig:
            plat.install_signal_handlers(loop, cb)
        loop.add_signal_handler.assert_not_called()
        assert sig.call_args_list[0].args[0] == signal.SIGINT
        handler = sig.call_args_list[0].args[1]
        handler(signal.SIGINT, None)
        loop.call_soon_threadsafe.assert_called_once_with(cb)

    def test_posix_uses_add_signal_handler(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        loop = MagicMock(spec=asyncio.AbstractEventLoop)
        cb = MagicMock()
        with patch("bot.platform.signal.signal") as sig:
            plat.install_signal_handlers(loop, cb)
        sig.assert_not_called()
        registered = {c.args[0] for c in loop.add_signal_handler.call_args_list}
        assert {signal.SIGINT, signal.SIGTERM} <= registered

    def test_posix_fallback_on_not_implemented(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")
        loop = MagicMock(spec=asyncio.AbstractEventLoop)
        loop.add_signal_handler.side_effect = NotImplementedError
        with patch("bot.platform.signal.signal") as sig:
            plat.install_signal_handlers(loop, MagicMock())
        assert sig.called


def test_windows_bundled_opus_tried_before_find_library(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with (
        patch("bot.platform.discord.opus.is_loaded", return_value=False),
        patch("bot.platform.discord.opus.load_opus", side_effect=OSError) as lo,
        patch("bot.platform.ctypes.util.find_library", return_value="found.dll"),
    ):
        assert plat.load_opus("explicit.dll") is None
    names = [c.args[0] for c in lo.call_args_list]
    assert names[0] == "explicit.dll"
    assert "libopus-0.x" in names[1] and names[1].endswith(".dll")
    assert names.index("found.dll") > 1


def test_install_signal_handlers_returns_restore(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    loop = MagicMock(spec=asyncio.AbstractEventLoop)
    sentinel = object()
    with patch("bot.platform.signal.signal", return_value=sentinel) as sig:
        restore = plat.install_signal_handlers(loop, MagicMock())
        n = sig.call_count
        restore()
    assert sig.call_count == 2 * n
    assert sig.call_args.args[1] is sentinel


def test_install_signal_handlers_posix_restore(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    loop = MagicMock(spec=asyncio.AbstractEventLoop)
    restore = plat.install_signal_handlers(loop, MagicMock())
    restore()
    assert loop.remove_signal_handler.called
