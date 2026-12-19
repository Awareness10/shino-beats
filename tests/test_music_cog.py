from __future__ import annotations

import asyncio
from collections import deque
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from discord.ext import commands

from bot.errors import ResolveError
from bot.music_cog import Music
from bot.player import PlayerManager
from tests.conftest import make_track


@pytest.fixture
def bot():
    b = MagicMock()
    b.loop = MagicMock()
    b.user = MagicMock()
    b.user.id = 99
    return b


@pytest.fixture
def players():
    m = MagicMock()
    m.remove = AsyncMock()
    return m


@pytest.fixture
def cog(bot, players):
    return Music(bot, spotify=None, players=players)


@pytest.fixture
def ctx():
    c = MagicMock()
    c.respond = AsyncMock()
    c.defer = AsyncMock()
    c.followup = MagicMock()
    c.followup.send = AsyncMock()
    c.guild_id = 1
    c.response.is_done.return_value = False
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
    async def test_no_results(self, mock_resolve, cog, ctx, mock_player):
        cog.players.get.return_value = mock_player
        await Music.play.callback(cog, ctx, "nonexistent")
        ctx.followup.send.assert_awaited_once()
        assert "No results" in ctx.followup.send.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_single_track_now_playing(self, mock_resolve, cog, ctx, mock_player):
        track = make_track(1)
        mock_resolve.return_value = [track]
        mock_player.enqueue.return_value = 1
        mock_player.current = None

        async def set_current():
            mock_player.current = track

        mock_player.play_next = AsyncMock(side_effect=set_current)
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        ctx.followup.send.assert_awaited_once()
        msg = ctx.followup.send.call_args[0][0]
        assert "Now playing" in msg
        assert track.title in msg

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_queued_while_playing(self, mock_resolve, cog, ctx, mock_player):
        track = make_track(1)
        mock_resolve.return_value = [track]
        mock_player.enqueue.return_value = 1
        mock_player.current = make_track(0)
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        assert "Queued" in ctx.followup.send.call_args[0][0]

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_multiple_tracks_queued(self, mock_resolve, cog, ctx, mock_player):
        tracks = [make_track(i) for i in range(3)]
        mock_resolve.return_value = tracks
        mock_player.enqueue.return_value = 3
        mock_player.current = make_track(0)
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        assert "3" in ctx.followup.send.call_args[0][0]


# --- /skip ---


class TestSkip:
    @pytest.mark.asyncio
    async def test_skip_with_track(self, cog, ctx, mock_player):
        track = make_track(1)
        mock_player.skip.return_value = track
        cog.players.get.return_value = mock_player

        await Music.skip.callback(cog, ctx)

        assert track.title in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    async def test_skip_nothing_playing(self, cog, ctx, mock_player):
        mock_player.skip.return_value = None
        cog.players.get.return_value = mock_player

        await Music.skip.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /stop ---


class TestStop:
    @pytest.mark.asyncio
    async def test_stop(self, cog, ctx, mock_player):
        cog.players.get.return_value = mock_player

        await Music.stop.callback(cog, ctx)

        cog.players.remove.assert_awaited_once_with(mock_player.guild_id)
        assert "Stopped" in ctx.respond.call_args[0][0]


# --- /pause ---


class TestPause:
    @pytest.mark.asyncio
    async def test_pause_success(self, cog, ctx, mock_player):
        mock_player.pause.return_value = True
        cog.players.get.return_value = mock_player

        await Music.pause.callback(cog, ctx)

        assert "Paused" in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    async def test_pause_nothing(self, cog, ctx, mock_player):
        mock_player.pause.return_value = False
        cog.players.get.return_value = mock_player

        await Music.pause.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /resume ---


class TestResume:
    @pytest.mark.asyncio
    async def test_resume_success(self, cog, ctx, mock_player):
        mock_player.resume.return_value = True
        cog.players.get.return_value = mock_player

        await Music.resume.callback(cog, ctx)

        assert "Resumed" in ctx.respond.call_args[0][0]

    @pytest.mark.asyncio
    async def test_resume_nothing(self, cog, ctx, mock_player):
        mock_player.resume.return_value = False
        cog.players.get.return_value = mock_player

        await Music.resume.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- /queue ---


class TestQueue:
    @pytest.mark.asyncio
    async def test_empty_queue(self, cog, ctx, mock_player):
        mock_player.current = None
        mock_player.queue = []
        cog.players.get.return_value = mock_player

        await Music.queue.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True

    @pytest.mark.asyncio
    async def test_queue_with_tracks(self, cog, ctx, mock_player):
        mock_player.current = make_track(0)
        mock_player.queue = deque([make_track(1), make_track(2)])
        cog.players.get.return_value = mock_player

        await Music.queue.callback(cog, ctx)

        embed = ctx.respond.call_args[1]["embed"]
        field_names = [f.name for f in embed.fields]
        assert "Now Playing" in field_names
        assert "Up Next" in field_names


# --- /np ---


class TestNowPlaying:
    @pytest.mark.asyncio
    async def test_now_playing(self, cog, ctx, mock_player):
        mock_player.current = make_track(1)
        cog.players.get.return_value = mock_player

        await Music.now_playing.callback(cog, ctx)

        embed = ctx.respond.call_args[1]["embed"]
        assert "Now Playing" in embed.title

    @pytest.mark.asyncio
    async def test_nothing_playing(self, cog, ctx, mock_player):
        mock_player.current = None
        cog.players.get.return_value = mock_player

        await Music.now_playing.callback(cog, ctx)

        assert ctx.respond.call_args[1]["ephemeral"] is True


# --- helpers / new behaviour ---


class TestPlayMessage:
    def test_idle_single(self):
        t = make_track(1)
        assert Music._play_message(t, [t], 1, True) == f"Now playing: **{t.title}**"

    def test_idle_multi(self):
        t = make_track(1)
        msg = Music._play_message(t, [t, t, t], 3, True)
        assert msg == f"Now playing: **{t.title}**\nand queued 2 more track(s)"

    def test_idle_no_current(self):
        assert Music._play_message(None, [make_track(1)], 1, True) == "Now playing"

    def test_queued_single(self):
        t = make_track(1)
        assert Music._play_message(None, [t], 1, False) == f"Queued: **{t.title}**"

    def test_queued_multi(self):
        t = make_track(1)
        assert Music._play_message(None, [t, t], 2, False) == "Queued **2** tracks"


class TestPlayErrors:
    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_resolve_error_followup(self, mock_resolve, cog, ctx, mock_player):
        mock_resolve.side_effect = ResolveError("Couldn't read that Spotify link.")
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "https://open.spotify.com/track/x")

        assert ctx.followup.send.call_args[0][0] == "Couldn't read that Spotify link."
        mock_player.enqueue.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "exc", [discord.ClientException("x"), TimeoutError(), discord.Forbidden(MagicMock(), "x")]
    )
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_connect_failure(self, mock_resolve, exc, cog, ctx, mock_player):
        mock_player.connect.side_effect = exc
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        ctx.followup.send.assert_awaited_once()
        mock_resolve.assert_not_awaited()
        mock_player.enqueue.assert_not_called()


class TestErrorHook:
    @pytest.mark.asyncio
    async def test_respond_when_not_done(self, cog, ctx):
        await cog.cog_command_error(ctx, RuntimeError("boom"))
        assert ctx.respond.call_args[0][0] == "Something went wrong."
        assert ctx.respond.call_args[1]["ephemeral"] is True

    @pytest.mark.asyncio
    async def test_followup_when_done(self, cog, ctx):
        ctx.response.is_done.return_value = True
        await cog.cog_command_error(ctx, RuntimeError("boom"))
        assert ctx.followup.send.call_args[0][0] == "Something went wrong."

    @pytest.mark.asyncio
    async def test_dm(self, cog, ctx):
        ctx.guild_id = None
        with pytest.raises(commands.NoPrivateMessage):
            cog._player(ctx)
        await cog.cog_command_error(ctx, commands.NoPrivateMessage())
        assert ctx.respond.call_args[0][0] == "This command only works in a server."


class TestVoiceState:
    @pytest.mark.asyncio
    async def test_bot_disconnect_removes_dead_player(self, cog, bot, players):
        member = bot.user
        member.guild.id = 5
        players.peek.return_value.voice_client.is_connected.return_value = False
        after = MagicMock()
        after.channel = None
        await cog.on_voice_state_update(member, MagicMock(), after)
        players.remove.assert_awaited_once_with(5)

    @pytest.mark.asyncio
    async def test_connected_newer_player_kept(self, cog, bot, players):
        member = bot.user
        member.guild.id = 5
        players.peek.return_value.voice_client.is_connected.return_value = True
        after = MagicMock()
        after.channel = None
        await cog.on_voice_state_update(member, MagicMock(), after)
        players.remove.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_player_without_voice_client_kept(self, cog, bot, players):
        member = bot.user
        member.guild.id = 5
        players.peek.return_value.voice_client = None
        after = MagicMock()
        after.channel = None
        await cog.on_voice_state_update(member, MagicMock(), after)
        players.remove.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_other_member_ignored(self, cog, players):
        after = MagicMock()
        after.channel = None
        await cog.on_voice_state_update(MagicMock(), MagicMock(), after)
        players.remove.assert_not_awaited()


class TestErrorUnwrap:
    @pytest.mark.asyncio
    async def test_wrapped_no_private_message(self, cog, ctx):
        wrapper = Exception("wrapped")
        wrapper.original = commands.NoPrivateMessage()
        await cog.cog_command_error(ctx, wrapper)
        assert ctx.respond.call_args[0][0] == "This command only works in a server."


class TestStopRegression:
    @pytest.mark.asyncio
    async def test_concurrent_stop_and_listener_stop_once(self, bot, ctx):
        """/stop's disconnect fires the voice-state listener; vc.disconnect runs once."""
        manager = PlayerManager(bot)
        cog = Music(bot, None, players=manager)
        player = manager.get(1)
        vc = MagicMock()
        vc.is_connected.return_value = True
        vc.is_playing.return_value = False
        gate = asyncio.Event()
        calls = []

        async def disconnect():
            calls.append(1)
            vc.is_connected.return_value = False
            # the bot's own VOICE_STATE_UPDATE arrives while disconnect is in flight
            after = MagicMock()
            after.channel = None
            member = bot.user
            member.guild.id = 1
            await cog.on_voice_state_update(member, MagicMock(), after)
            await gate.wait()

        vc.disconnect = disconnect
        player.voice_client = vc
        task = asyncio.ensure_future(Music.stop.callback(cog, ctx))
        await asyncio.sleep(0.01)
        gate.set()
        await task
        assert calls == [1]
        assert manager.peek(1) is None

    @pytest.mark.asyncio
    async def test_listener_keeps_newer_player(self, bot):
        manager = PlayerManager(bot)
        cog = Music(bot, None, players=manager)
        newer = manager.get(1)
        newer.voice_client = MagicMock()
        newer.voice_client.is_connected.return_value = True
        after = MagicMock()
        after.channel = None
        member = bot.user
        member.guild.id = 1
        await cog.on_voice_state_update(member, MagicMock(), after)
        assert manager.peek(1) is newer
        newer.voice_client.disconnect.assert_not_called()


# --- slash option registration (regression: string annotations broke option parsing) ---

SLASH_COMMANDS = ["play", "skip", "stop", "pause", "resume", "queue", "now_playing"]


class TestSlashOptions:
    @pytest.mark.parametrize("name", SLASH_COMMANDS)
    def test_options_are_real_classes_without_ctx(self, cog, name):
        command = getattr(cog, name)
        for opt in command.options:
            assert opt.name != "ctx"
            assert isinstance(opt._raw_type, type), f"{opt.name}: {opt._raw_type!r}"

    def test_play_has_single_string_query_option(self, cog):
        from discord.enums import SlashCommandOptionType

        options = cog.play.options
        assert [o.name for o in options] == ["query"]
        assert options[0].input_type == SlashCommandOptionType.string

    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_play_invoke_reaches_cog_body(self, mock_resolve, cog, ctx, mock_player):
        track = make_track(1)
        mock_resolve.return_value = [track]
        mock_player.current = None

        async def set_current():
            mock_player.current = track

        mock_player.play_next = AsyncMock(side_effect=set_current)
        cog.players.get.return_value = mock_player
        ctx.interaction.data = {
            "options": [{"name": "query", "type": 3, "value": "fred again london"}]
        }

        # add_cog normally sets command.cog; do that by hand.
        command = cog.play
        command.cog = cog
        await command._invoke(ctx)

        mock_resolve.assert_awaited_once()
        assert mock_resolve.call_args[0][0] == "fred again london"
        assert track.title in ctx.followup.send.call_args[0][0]


class TestPlaybackStartFailure:
    @pytest.mark.asyncio
    @patch("bot.music_cog.resolve", new_callable=AsyncMock)
    async def test_first_track_fails_to_start(self, mock_resolve, cog, ctx, mock_player):
        mock_resolve.return_value = [make_track(1)]
        mock_player.current = None  # play_next leaves current unset
        cog.players.get.return_value = mock_player

        await Music.play.callback(cog, ctx, "test")

        ctx.followup.send.assert_awaited_once()
        assert ctx.followup.send.call_args[0][0] == "Couldn't start playback. Check the bot's logs."
        assert ctx.followup.send.call_args[1]["ephemeral"] is True
