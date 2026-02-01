from __future__ import annotations

import asyncio
import logging
from collections import deque

import discord

from bot.sources import FFMPEG_OPTS, Track

log = logging.getLogger(__name__)


class GuildPlayer:
    """Manages audio playback and queue for a single guild."""

    def __init__(self, bot: discord.Bot, guild_id: int) -> None:
        self.bot = bot
        self.guild_id = guild_id
        self.queue: deque[Track] = deque()
        self.current: Track | None = None
        self.voice_client: discord.VoiceClient | None = None
        self._idle_task: asyncio.Task | None = None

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

        if not self.queue:
            self.current = None
            self._start_idle()
            return

        self._cancel_idle()
        self.current = self.queue.popleft()

        if not self.voice_client or not self.voice_client.is_connected():
            return

        source = discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(self.current.url, **FFMPEG_OPTS),  # type: ignore[arg-type]
            volume=1.0,
        )

        def after_callback(err: Exception | None) -> None:
            coro = self.play_next(err)
            asyncio.run_coroutine_threadsafe(coro, self.bot.loop)

        self.voice_client.play(source, after=after_callback)
        # Set after play() so the encoder is initialized
        self.voice_client.encoder.set_bitrate(128)

    async def skip(self) -> Track | None:
        skipped = self.current
        if self.voice_client and self.voice_client.is_playing():
            self.voice_client.stop()  # triggers after callback -> play_next
        return skipped

    async def stop(self) -> None:
        self.queue.clear()
        self.current = None
        if self.voice_client:
            self.voice_client.stop()
            await self.voice_client.disconnect()
            self.voice_client = None
        self._cancel_idle()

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
            vc = self.voice_client
            if vc and vc.is_connected() and not vc.is_playing():
                await vc.disconnect()
                self.voice_client = None

        self._idle_task = asyncio.ensure_future(_disconnect_after_idle())

    def _cancel_idle(self) -> None:
        if self._idle_task and not self._idle_task.done():
            self._idle_task.cancel()
            self._idle_task = None


# Per-guild player registry
_players: dict[int, GuildPlayer] = {}


def get_player(bot: discord.Bot, guild_id: int) -> GuildPlayer:
    if guild_id not in _players:
        _players[guild_id] = GuildPlayer(bot, guild_id)
    return _players[guild_id]
