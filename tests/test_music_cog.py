from __future__ import annotations

from collections import deque
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.music_cog import Music
from tests.conftest import make_track


@pytest.fixture
def bot():
    b = MagicMock()
    b.loop = MagicMock()
    return b


@pytest.fixture
def cog(bot):
    return Music(bot, spotify=None)


@pytest.fixture
def ctx():
    c = MagicMock()
    c.respond = AsyncMock()
    c.defer = AsyncMock()
    c.followup = MagicMock()
    c.followup.send = AsyncMock()
    c.guild_id = 1
    author = MagicMock(spec=discord.Member)
    author.voice.channel = MagicMock()
    c.author = author
    return c


@pytest.fixture
def mock_player():
    p = MagicMock()
    p.connect = AsyncMock()
    p.play_next = AsyncMock()
    p.skip = AsyncMock()
    p.stop = AsyncMock()
    p.current = None
    p.queue = []
    p.enqueue = MagicMock(return_value=1)
    p.pause = MagicMock(return_value=False)
    p.resume = MagicMock(return_value=False)
    return p


# --- /play ---


class TestPlay:
    @pytest.mark.asyncio
    async def test_not_in_voice(self, cog, ctx):
        ctx.author = MagicMock(spec=discord.User)  # User has no .voice
        await Music.play.callback(cog, ctx, "test")
        ctx.respond.assert_awaited_once()
        assert "voice channel" in ctx.respond.call_args[0][0]
        assert ctx.respond.call_args[1]["ephemeral"] is True

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock, return_value=[])
    @patch("bot.music_cog.get_player")
    async def test_no_results(self, mock_gp, mock_resolve, cog, ctx, mock_player):
        mock_gp.return_value = mock_player
        await Music.play.callback(cog, ctx, "nonexistent")
        ctx.followup.send.assert_awaited_once()
        assert "No results" in ctx.followup.send.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    @patch("bot.music_cog.get_player")
    async def test_single_track_now_playing(self, mock_gp, mock_resolve, cog, ctx, mock_player):
        track = make_track(1)
        mock_resolve.return_value = [track]
        mock_player.enqueue.return_value = 1
        mock_player.current = None

        async def set_current():
            mock_player.current = track

        mock_player.play_next = AsyncMock(side_effect=set_current)
        mock_gp.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        ctx.followup.send.assert_awaited_once()
        msg = ctx.followup.send.call_args[0][0]
        assert "Now playing" in msg
        assert track.title in msg

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    @patch("bot.music_cog.get_player")
    async def test_queued_while_playing(self, mock_gp, mock_resolve, cog, ctx, mock_player):
        track = make_track(1)
        mock_resolve.return_value = [track]
        mock_player.enqueue.return_value = 1
        mock_player.current = make_track(0)
        mock_gp.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        assert "Queued" in ctx.followup.send.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    @patch("bot.music_cog.get_player")
    async def test_multiple_tracks_queued(self, mock_gp, mock_resolve, cog, ctx, mock_player):
        tracks = [make_track(i) for i in range(3)]
        mock_resolve.return_value = tracks
        mock_player.enqueue.return_value = 3
        mock_player.current = make_track(0)
        mock_gp.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        assert "3" in ctx.followup.send.call_args[0][0]


# --- /skip ---


class TestSkip:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_skip_with_track(self, mock_gp, cog, ctx, mock_player):
        track = make_track(1)
        mock_player.skip.return_value = track
        mock_gp.return_value = mock_player

        await Music.skip.callback(cog, ctx)

        assert track.title in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_skip_nothing_playing(self, mock_gp, cog, ctx, mock_player):
        mock_player.skip.return_value = None
        mock_gp.return_value = mock_player

        await Music.skip.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /stop ---


class TestStop:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_stop(self, mock_gp, cog, ctx, mock_player):
        mock_gp.return_value = mock_player

        await Music.stop.callback(cog, ctx)

        mock_player.stop.assert_awaited_once()
        assert "Stopped" in ctx.respond.call_args[0][0]


# --- /pause ---


class TestPause:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_pause_success(self, mock_gp, cog, ctx, mock_player):
        mock_player.pause.return_value = True
        mock_gp.return_value = mock_player

        await Music.pause.callback(cog, ctx)

        assert "Paused" in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_pause_nothing(self, mock_gp, cog, ctx, mock_player):
        mock_player.pause.return_value = False
        mock_gp.return_value = mock_player

        await Music.pause.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /resume ---


class TestResume:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_resume_success(self, mock_gp, cog, ctx, mock_player):
        mock_player.resume.return_value = True
        mock_gp.return_value = mock_player

        await Music.resume.callback(cog, ctx)

        assert "Resumed" in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_resume_nothing(self, mock_gp, cog, ctx, mock_player):
        mock_player.resume.return_value = False
        mock_gp.return_value = mock_player

        await Music.resume.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /queue ---


class TestQueue:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_empty_queue(self, mock_gp, cog, ctx, mock_player):
        mock_player.current = None
        mock_player.queue = []
        mock_gp.return_value = mock_player

        await Music.queue.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True

    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_queue_with_tracks(self, mock_gp, cog, ctx, mock_player):
        mock_player.current = make_track(0)
        mock_player.queue = deque([make_track(1), make_track(2)])
        mock_gp.return_value = mock_player

        await Music.queue.callback(cog, ctx)

        embed = ctx.respond.call_args[1]["embed"]
        field_names = [f.name for f in embed.fields]
        assert "Now Playing" in field_names
        assert "Up Next" in field_names


# --- /np ---


class TestNowPlaying:
    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_now_playing(self, mock_gp, cog, ctx, mock_player):
        mock_player.current = make_track(1)
        mock_gp.return_value = mock_player

        await Music.now_playing.callback(cog, ctx)

        embed = ctx.respond.call_args[1]["embed"]
        assert "Now Playing" in embed.title

    @pytest.mark.asyncio
    @patch("bot.music_cog.get_player")
    async def test_nothing_playing(self, mock_gp, cog, ctx, mock_player):
        mock_player.current = None
        mock_gp.return_value = mock_player

        await Music.now_playing.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True
