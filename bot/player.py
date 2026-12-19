from __future__ import annotations

import asyncio
import concurrent.futures
import logging
from collections import deque
from collections.abc import Callable
from urllib.parse import urlparse

import discord

from bot.sources import FFMPEG_OPTS, Track

log = logging.getLogger(__name__)


def _log_future_exc(fut: concurrent.futures.Future) -> None:
    if fut.cancelled():
        return
    exc = fut.exception()
    if exc is not None:
        log.error("play_next failed", exc_info=exc)


class GuildPlayer:
    """Manages audio playback and queue for a single guild."""

    def __init__(
        self,
        bot: discord.Bot,
        guild_id: int,
        *,
        ffmpeg: str = "ffmpeg",
        on_idle_disconnect: Callable[[int], None] | None = None,
    ) -> None:
        self.bot = bot
        self.guild_id = guild_id
        self.ffmpeg = ffmpeg
        self._on_idle_disconnect = on_idle_disconnect
        self._loop: asyncio.AbstractEventLoop | None = None
        self.queue: deque[Track] = deque()
        self.current: Track | None = None
        self.voice_client: discord.VoiceClient | None = None
        self._idle_task: asyncio.Task | None = None
        self._diag_task: asyncio.Task | None = None

    async def connect(self, channel: discord.VoiceChannel | discord.StageChannel) -> None:
        if self.voice_client and self.voice_client.is_connected():
            current = self.voice_client.channel
            if getattr(current, "id", None) != channel.id:
                await self.voice_client.move_to(channel)
        else:
            self.voice_client = await channel.connect()
        self._cancel_idle()

    def enqueue(self, tracks: list[Track]) -> int:
        for t in tracks:
            self.queue.append(t)
        return len(tracks)

    async def play_next(self, error: Exception | None = None) -> None:
        if error:
            log.error("Player error: %s", error)

        while True:
            if not self.queue:
                self.current = None
                self._start_idle()
                return

            if not self.voice_client or not self.voice_client.is_connected():
                log.warning(
                    "Guild %s: not connected to voice; leaving queue intact.", self.guild_id
                )
                self.current = None
                return

            self._cancel_idle()
            track = self.current = self.queue.popleft()
            try:
                self._start_track(track)
            except Exception:
                log.exception(
                    "Guild %s: failed to start playback of %r; skipping.",
                    self.guild_id,
                    track.title,
                )
                self.current = None
                continue
            return

    def _start_track(self, track: Track) -> None:
        vc = self.voice_client
        assert vc is not None
        loop = self._loop = asyncio.get_running_loop()
        log.info("Now playing: %s (guild %s, ffmpeg=%s)", track.title, self.guild_id, self.ffmpeg)
        log.debug("Stream host: %s", urlparse(track.url).hostname)

        source = discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(
                track.url,
                executable=self.ffmpeg,
                **FFMPEG_OPTS,  # type: ignore[arg-type]
            ),
            volume=1.0,
        )

        def after_callback(err: Exception | None) -> None:
            if err is not None:
                log.warning("Guild %s: playback error for %r: %s", self.guild_id, track.title, err)
            if loop.is_closed():
                log.debug("Loop closed; dropping after-callback for guild %s", self.guild_id)
                return
            coro = self.play_next(err)
            try:
                fut = asyncio.run_coroutine_threadsafe(coro, loop)
            except RuntimeError:
                coro.close()
                log.debug("Loop closed; dropping after-callback for guild %s", self.guild_id)
                return
            fut.add_done_callback(_log_future_exc)

        vc.play(source, after=after_callback)
        self._cancel_diag()
        self._diag_task = asyncio.ensure_future(self._log_voice_state())
        if vc.is_playing() and not vc.is_connected():
            log.warning("Guild %s: voice client is playing but not connected.", self.guild_id)
        # Set after play() so the encoder is initialized; never let this break playback.
        try:
            encoder = getattr(vc, "encoder", None)
            if encoder is not None:
                encoder.set_bitrate(128)
        except Exception as e:  # noqa: BLE001
            log.debug("Could not set encoder bitrate: %s", e)

    async def skip(self) -> Track | None:
        skipped = self.current
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.stop()  # triggers after callback -> play_next
        return skipped

    async def stop(self) -> None:
        self.queue.clear()
        self.current = None
        self._cancel_idle()
        self._cancel_diag()
        # Detach first so re-entrant stop() calls are no-ops.
        vc, self.voice_client = self.voice_client, None
        if vc:
            vc.stop()
            await vc.disconnect()

    def pause(self) -> bool:
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.pause()
            return True
        return False

    def resume(self) -> bool:
        if self.voice_client and self.voice_client.is_paused():
            self.voice_client.resume()
            return True
        return False

    def _start_idle(self) -> None:
        self._cancel_idle()

        async def _disconnect_after_idle() -> None:
            await asyncio.sleep(60)
            # Forget this task so _cancel_idle() cannot cancel an in-flight disconnect.
            self._idle_task = None
            vc = self.voice_client
            if vc and vc.is_connected() and not vc.is_playing():
                self.voice_client = None
                try:
                    await vc.disconnect()
                finally:
                    if self._on_idle_disconnect:
                        self._on_idle_disconnect(self.guild_id)

        self._idle_task = asyncio.ensure_future(_disconnect_after_idle())

    def _voice_state_report(self) -> tuple[str, bool]:
        """Describe the voice client state; never raises. Second item: DAVE not ready."""
        vc = self.voice_client
        try:
            connected = getattr(vc, "is_connected", lambda: None)()
            playing = getattr(vc, "is_playing", lambda: None)()
        except Exception:  # noqa: BLE001
            connected = playing = "?"
        session = getattr(getattr(vc, "_connection", None), "dave_session", None)
        if session is None:
            dave = "none"
            not_ready = False
        else:
            ready = getattr(session, "ready", None)
            dave = repr(ready) if ready is not None else f"unknown({type(session).__name__})"
            not_ready = ready is not None and not ready
        encoder = getattr(vc, "encoder", None)
        line = (
            f"Voice state (guild {self.guild_id}): connected={connected}, playing={playing}, "
            f"dave_ready={dave}, encoder={'set' if encoder else 'none'}"
        )
        return line, not_ready

    async def _log_voice_state(self, delay: float = 1.0) -> None:
        try:
            await asyncio.sleep(delay)
            line, not_ready = self._voice_state_report()
            log.info(line)
            if not_ready:
                log.warning(
                    "DAVE session not ready: audio will be dropped by Discord clients; "
                    "see Pycord #3442"
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.debug("Voice state diagnostic failed", exc_info=True)

    def _cancel_diag(self) -> None:
        if self._diag_task and not self._diag_task.done():
            self._diag_task.cancel()
        self._diag_task = None

    def _cancel_idle(self) -> None:
        if self._idle_task and not self._idle_task.done():
            self._idle_task.cancel()
            self._idle_task = None


class PlayerManager:
    """Owns the per-guild GuildPlayer instances."""

    def __init__(self, bot: discord.Bot, *, ffmpeg: str = "ffmpeg") -> None:
        self.bot = bot
        self.ffmpeg = ffmpeg
        self._by_guild: dict[int, GuildPlayer] = {}

    def get(self, guild_id: int) -> GuildPlayer:
        if guild_id not in self._by_guild:
            self._by_guild[guild_id] = GuildPlayer(
                self.bot,
                guild_id,
                ffmpeg=self.ffmpeg,
                on_idle_disconnect=self._drop,
            )
        return self._by_guild[guild_id]

    def peek(self, guild_id: int) -> GuildPlayer | None:
        return self._by_guild.get(guild_id)

    def _drop(self, guild_id: int) -> None:
        self._by_guild.pop(guild_id, None)

    async def remove(self, guild_id: int) -> None:
        player = self._by_guild.pop(guild_id, None)
        if player:
            await player.stop()

    async def shutdown(self) -> None:
        for guild_id in list(self._by_guild):
            try:
                await self.remove(guild_id)
            except Exception:
                log.exception("Error stopping player for guild %s", guild_id)

    def __len__(self) -> int:
        return len(self._by_guild)
