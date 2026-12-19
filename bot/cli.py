from __future__ import annotations

import argparse
import asyncio
import contextlib
import importlib
import logging
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import discord
import spotipy

from bot import __version__
from bot.config import Settings, load_env_file, load_settings
from bot.errors import ConfigError
from bot.music_cog import Music
from bot.platform import (
    configure_console_utf8,
    find_ffmpeg,
    install_signal_handlers,
    load_opus,
    loop_factory,
    user_cache_dir,
)
from bot.player import PlayerManager
from bot.sources import _create_spotify, set_ytdl_cache_dir

log = logging.getLogger("bot.cli")

LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]
SHUTDOWN_TIMEOUT = 15


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="shino-beats", description="High quality Discord music bot.")
    p.add_argument(
        "command",
        nargs="?",
        choices=["run", "check"],
        default="run",
        help="run the bot (default) or check the environment",
    )
    p.add_argument("--config", type=Path, help="path to bot_config.json")
    p.add_argument("--env-file", type=Path, help="path to a .env file to load first")
    p.add_argument(
        "--log-level",
        choices=LOG_LEVELS,
        default=None,
        help="log level (default: SHINO_LOG_LEVEL or INFO)",
    )
    p.add_argument("--ffmpeg", help="path to the ffmpeg executable")
    p.add_argument("--opus", help="path to the libopus library")
    p.add_argument("--no-uvloop", action="store_true", help="do not use uvloop even if installed")
    p.add_argument("--check", action="store_true", help="same as the 'check' command")
    p.add_argument("--online", action="store_true", help="with check: also log in to Discord")
    p.add_argument("--version", action="version", version=f"shino-beats {__version__}")
    return p


def _setup_logging(level: str | None) -> None:
    name = (level or os.environ.get("SHINO_LOG_LEVEL") or "INFO").upper()
    if name not in LOG_LEVELS:
        name = "INFO"
    logging.basicConfig(
        level=getattr(logging, name),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _ffmpeg_works(ffmpeg: str) -> bool:
    try:
        result = subprocess.run([ffmpeg, "-version"], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


async def _online_check(token: str) -> None:
    bot = discord.Bot(intents=discord.Intents.default())
    try:
        await bot.login(token)
    finally:
        await bot.close()


def _report(ok: bool, text: str) -> bool:
    print(f"[{'OK' if ok else 'FAIL'}] {text}")
    return ok


def _run_check(settings: Settings, ffmpeg: str | None, opus: str | None, *, online: bool) -> int:
    results = [
        _report(
            bool(ffmpeg) and _ffmpeg_works(ffmpeg or ""),
            f"ffmpeg: {ffmpeg}" if ffmpeg else "ffmpeg: not found",
        )
    ]
    results.append(_report(bool(opus), f"opus: {opus}" if opus else "opus: not loaded"))
    try:
        importlib.import_module("nacl")
        nacl_ok = True
    except ImportError:
        nacl_ok = False
    results.append(_report(nacl_ok, "PyNaCl importable"))
    results.append(_report(bool(settings.token.strip()), "Discord token present"))
    if online:
        try:
            asyncio.run(_online_check(settings.token))
            results.append(_report(True, "Discord login"))
        except Exception as e:  # noqa: BLE001
            results.append(_report(False, f"Discord login: {type(e).__name__}"))
    return 0 if all(results) else 1


def _build_bot() -> discord.Bot:
    intents = discord.Intents.default()
    intents.message_content = True
    bot = discord.Bot(intents=intents)

    @bot.event
    async def on_ready() -> None:
        if bot.user:
            log.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)
        log.info("Guilds: %d", len(bot.guilds))

    return bot


async def _serve(settings: Settings, ffmpeg: str, spotify: spotipy.Spotify | None) -> None:
    # Build the bot inside the running loop so it binds to that loop; `async with bot`
    # additionally rebinds bot.loop/http/state to it.
    bot = _build_bot()
    music = Music(bot, spotify, PlayerManager(bot, ffmpeg=ffmpeg))
    bot.add_cog(music)
    token = settings.token
    async with bot:
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        signals = 0

        def on_signal() -> None:
            nonlocal signals
            signals += 1
            if signals == 1:
                stop.set()
            else:
                log.error("Second signal received; forcing exit.")
                os._exit(1)

        restore = install_signal_handlers(loop, on_signal)
        start_task = asyncio.create_task(bot.start(token))
        stop_task = asyncio.create_task(stop.wait())
        try:
            done, _ = await asyncio.wait(
                {start_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if start_task in done:
                start_task.result()
            else:
                log.info("Shutting down.")
        finally:
            stop_task.cancel()

            async def _shutdown() -> None:
                try:
                    await music.players.shutdown()
                finally:
                    await bot.close()

            try:
                await asyncio.wait_for(_shutdown(), timeout=SHUTDOWN_TIMEOUT)
            except TimeoutError:
                log.error("Shutdown timed out after %ss.", SHUTDOWN_TIMEOUT)
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await start_task
            restore()


def _run(settings: Settings, ffmpeg: str | None, *, use_uvloop: bool) -> int:
    if not ffmpeg:
        log.error("ffmpeg not found. Install it or pass --ffmpeg / set FFMPEG_PATH.")
        return 1

    spotify = None
    if settings.spotify_client_id and settings.spotify_client_secret:
        spotify = _create_spotify(settings.spotify_client_id, settings.spotify_client_secret)
        log.info("Spotify integration enabled.")
    else:
        log.info("No Spotify credentials found. Spotify links won't be resolved.")

    try:
        with asyncio.Runner(loop_factory=loop_factory(use_uvloop)) as runner:
            runner.run(_serve(settings, ffmpeg, spotify))
    except discord.LoginFailure:
        log.error("Invalid Discord token.")
        return 1
    except discord.PrivilegedIntentsRequired:
        log.error("Enable the Message Content intent in the Developer Portal.")
        return 1
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Bot crashed.")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_console_utf8()
    _setup_logging(args.log_level)

    try:
        if args.env_file:
            load_env_file(args.env_file)
        settings = load_settings(args.config)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    cache = user_cache_dir() / "yt-dlp"
    try:
        cache.mkdir(parents=True, exist_ok=True)
    except OSError:
        set_ytdl_cache_dir(None)
    else:
        set_ytdl_cache_dir(cache)

    ffmpeg = find_ffmpeg(args.ffmpeg)
    opus = load_opus(args.opus)

    if args.command == "check" or args.check:
        return _run_check(settings, ffmpeg, opus, online=args.online)
    if not opus:
        log.warning("libopus not loaded; voice playback may fail. Use --opus or OPUS_LIBRARY.")
    return _run(settings, ffmpeg, use_uvloop=not args.no_uvloop)
