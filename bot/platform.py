from __future__ import annotations

import asyncio
import contextlib
import ctypes.util
import importlib
import logging
import os
import shutil
import signal
import sys
from collections.abc import Callable
from pathlib import Path

import discord

log = logging.getLogger(__name__)

APP_NAME = "shino-beats"

OPUS_CANDIDATES: dict[str, list[str]] = {
    "darwin": [
        "/opt/homebrew/lib/libopus.dylib",
        "/usr/local/lib/libopus.dylib",
        "/opt/local/lib/libopus.dylib",
    ],
    "linux": ["libopus.so.0", "libopus.so"],
    "freebsd": ["/usr/local/lib/libopus.so", "/usr/pkg/lib/libopus.so"],
    "openbsd": ["/usr/local/lib/libopus.so", "/usr/pkg/lib/libopus.so"],
    "netbsd": ["/usr/local/lib/libopus.so", "/usr/pkg/lib/libopus.so"],
}


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


def user_config_dir() -> Path:
    try:
        if sys.platform == "win32":
            base = _env_path("APPDATA")
            if base:
                return base / APP_NAME
            return Path.home() / "AppData" / "Roaming" / APP_NAME
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / APP_NAME
        return (_env_path("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_NAME
    except RuntimeError:
        return Path(".shino-beats")


def user_cache_dir() -> Path:
    try:
        if sys.platform == "win32":
            base = _env_path("LOCALAPPDATA")
            if base:
                return base / APP_NAME / "Cache"
            return Path.home() / "AppData" / "Local" / APP_NAME / "Cache"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Caches" / APP_NAME
        return (_env_path("XDG_CACHE_HOME") or Path.home() / ".cache") / APP_NAME
    except RuntimeError:
        return Path(".shino-beats") / "cache"


def find_ffmpeg(explicit: str | None = None) -> str | None:
    """Explicit path > FFMPEG_PATH env > PATH lookup."""
    for candidate in (explicit, os.environ.get("FFMPEG_PATH")):
        if candidate:
            return candidate if Path(candidate).is_file() else shutil.which(candidate)
    return shutil.which("ffmpeg")


def _platform_candidates() -> list[str]:
    for prefix, libs in OPUS_CANDIDATES.items():
        if sys.platform.startswith(prefix):
            return libs
    return []


def load_opus(explicit: str | None = None) -> str | None:
    """Load libopus. Order: explicit > OPUS_LIBRARY env > find_library > known paths."""
    if discord.opus.is_loaded():
        return "preloaded"
    candidates: list[str] = []
    for c in (explicit, os.environ.get("OPUS_LIBRARY")):
        if c:
            candidates.append(c)
    if sys.platform == "win32":
        arch = "x64" if sys.maxsize > 2**32 else "x86"
        candidates.append(str(Path(discord.__file__).parent / "bin" / f"libopus-0.{arch}.dll"))
    found = ctypes.util.find_library("opus")
    if found:
        candidates.append(found)
    candidates.extend(_platform_candidates())
    if sys.platform == "win32":
        candidates.append("libopus-0.dll")
    for name in candidates:
        try:
            discord.opus.load_opus(name)
        except Exception as e:  # noqa: BLE001 - OSError and friends; try the next one
            log.debug("Could not load opus from %s: %s", name, e)
            continue
        if discord.opus.is_loaded():
            return name
    return None


def configure_console_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def loop_factory(use_uvloop: bool) -> Callable[[], asyncio.AbstractEventLoop] | None:
    if not use_uvloop or sys.platform == "win32":
        return None
    try:
        uvloop = importlib.import_module("uvloop")
    except ImportError:
        return None
    return uvloop.new_event_loop  # type: ignore[no-any-return]


def install_signal_handlers(
    loop: asyncio.AbstractEventLoop, on_signal: Callable[[], None]
) -> Callable[[], None]:
    """Install shutdown signal handlers; return a callable that restores the old ones."""
    names = ["SIGINT", "SIGTERM", "SIGHUP"]
    if sys.platform == "win32":
        names = ["SIGINT", "SIGBREAK"]
    sigs = [getattr(signal, n) for n in names if hasattr(signal, n)]
    if sys.platform != "win32":
        try:
            for sig in sigs:
                loop.add_signal_handler(sig, on_signal)
        except NotImplementedError:
            pass
        else:

            def restore_posix() -> None:
                for sig in sigs:
                    with contextlib.suppress(Exception):
                        loop.remove_signal_handler(sig)

            return restore_posix

    previous: dict[int, object] = {}
    for sig in sigs:
        previous[sig] = signal.signal(sig, lambda _s, _f: loop.call_soon_threadsafe(on_signal))

    def restore() -> None:
        for sig, old in previous.items():
            with contextlib.suppress(Exception):
                signal.signal(sig, old)  # type: ignore[arg-type]

    return restore
