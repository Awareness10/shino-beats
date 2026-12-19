from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from bot.player import GuildPlayer, PlayerManager
from tests.conftest import make_track


async def test_get_creates_and_reuses(mock_bot):
    m = PlayerManager(mock_bot, ffmpeg="/x/ffmpeg")
    p = m.get(1)
    assert isinstance(p, GuildPlayer) and p.ffmpeg == "/x/ffmpeg"
    assert m.get(1) is p
    assert m.get(2) is not p
    assert len(m) == 2


async def test_peek(mock_bot):
    m = PlayerManager(mock_bot)
    assert m.peek(1) is None
    p = m.get(1)
    assert m.peek(1) is p


async def test_remove_stops_and_drops(mock_bot):
    m = PlayerManager(mock_bot)
    p = m.get(1)
    p.stop = AsyncMock()
    await m.remove(1)
    p.stop.assert_awaited_once()
    assert m.peek(1) is None
    await m.remove(1)  # no-op


async def test_shutdown_removes_all_even_on_error(mock_bot):
    m = PlayerManager(mock_bot)
    a, b = m.get(1), m.get(2)
    a.stop = AsyncMock(side_effect=RuntimeError("boom"))
    b.stop = AsyncMock()
    await m.shutdown()
    b.stop.assert_awaited_once()
    assert len(m) == 0


async def test_idle_disconnect_drops_player(mock_bot, mock_voice_client):
    m = PlayerManager(mock_bot)
    p = m.get(1)
    p.voice_client = mock_voice_client
    with patch("bot.player.asyncio.sleep", new=AsyncMock()):
        p._start_idle()
        await p._idle_task
    mock_voice_client.disconnect.assert_awaited_once()
    assert m.peek(1) is None


async def test_play_next_disconnected_keeps_queue(mock_bot, caplog):
    p = GuildPlayer(mock_bot, 1)
    p.enqueue([make_track(1)])
    with caplog.at_level(logging.WARNING, logger="bot.player"):
        await p.play_next()
    assert len(p.queue) == 1 and p.current is None
    assert "not connected" in caplog.text


async def test_ffmpeg_executable_passed(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, 1, ffmpeg="/opt/ff")
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio") as ff, patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    assert ff.call_args.kwargs["executable"] == "/opt/ff"
    mock_voice_client.encoder.set_bitrate.assert_called_once_with(128)


async def test_encoder_failure_does_not_raise(mock_bot, mock_voice_client):
    mock_voice_client.encoder.set_bitrate.side_effect = RuntimeError("x")
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    assert p.current is not None


async def test_after_callback_exception_logged(mock_bot, mock_voice_client, caplog):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    after = mock_voice_client.play.call_args.kwargs["after"]

    async def boom(err=None):
        raise RuntimeError("kaboom")

    p.play_next = boom
    with caplog.at_level(logging.ERROR, logger="bot.player"):
        after(None)
        import asyncio

        for _ in range(5):
            await asyncio.sleep(0.01)
    assert "play_next failed" in caplog.text
    assert "kaboom" in caplog.text


async def test_idle_disconnect_survives_listener_remove_then_rejoin(mock_bot):
    """Idle disconnect must complete cleanup even if the voice-state listener fires mid-way."""
    m = PlayerManager(mock_bot)
    p = m.get(1)
    vc = MagicMock()
    vc.is_connected.return_value = True
    vc.is_playing.return_value = False
    finished = []

    async def disconnect():
        vc.is_connected.return_value = False
        await m.remove(1)  # listener-style cleanup while disconnect is in flight
        await asyncio.sleep(0)
        finished.append(True)

    vc.disconnect = disconnect
    p.voice_client = vc
    with patch("bot.player.asyncio.sleep", new=AsyncMock()):
        p._start_idle()
        task = p._idle_task
        await task
    assert finished == [True] and not task.cancelled()
    assert p.voice_client is None
    # /play again: a fresh player connects cleanly
    p2 = m.get(1)
    assert p2 is not p
    chan = MagicMock()
    chan.connect = AsyncMock(return_value=MagicMock())
    await p2.connect(chan)
    chan.connect.assert_awaited_once()


async def test_stop_is_idempotent(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    await asyncio.gather(p.stop(), p.stop())
    mock_voice_client.disconnect.assert_awaited_once()


async def test_after_callback_with_closed_loop_is_quiet(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    after = mock_voice_client.play.call_args.kwargs["after"]
    with patch("bot.player.asyncio.run_coroutine_threadsafe", side_effect=RuntimeError):
        after(None)  # must not raise


async def test_ffmpeg_failure_skips_to_next_and_logs(mock_bot, mock_voice_client, caplog):
    p = GuildPlayer(mock_bot, 7)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1), make_track(2)])
    calls = []

    def fake_ffmpeg(url, **kw):
        calls.append(url)
        if len(calls) == 1:
            raise discord.ClientException("ffmpeg was not found")
        return MagicMock()

    with (
        patch("discord.FFmpegPCMAudio", side_effect=fake_ffmpeg),
        patch("discord.PCMVolumeTransformer"),
        caplog.at_level(logging.ERROR, logger="bot.player"),
    ):
        await p.play_next()
    assert "Track 1" in caplog.text and "Guild 7" in caplog.text
    assert p.current is not None and p.current.title == "Track 2"
    mock_voice_client.play.assert_called_once()


async def test_all_tracks_failing_leaves_no_stuck_current(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1), make_track(2)])
    with patch("discord.FFmpegPCMAudio", side_effect=RuntimeError("x")):
        await p.play_next()
    assert p.current is None and len(p.queue) == 0
    assert p._idle_task is not None
    p._cancel_idle()


async def test_after_error_logged_as_warning(mock_bot, mock_voice_client, caplog):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    after = mock_voice_client.play.call_args.kwargs["after"]
    p.play_next = AsyncMock()
    with caplog.at_level(logging.WARNING, logger="bot.player"):
        after(RuntimeError("ffmpeg exited 1"))
        await asyncio.sleep(0.02)
    assert "ffmpeg exited 1" in caplog.text


async def test_now_playing_logged_without_full_url(mock_bot, mock_voice_client, caplog):
    p = GuildPlayer(mock_bot, 1, ffmpeg="/opt/ff")
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with (
        patch("discord.FFmpegPCMAudio"),
        patch("discord.PCMVolumeTransformer"),
        caplog.at_level(logging.DEBUG, logger="bot.player"),
    ):
        await p.play_next()
    assert "Now playing: Track 1" in caplog.text and "/opt/ff" in caplog.text
    assert "example.com" in caplog.text and "http://example.com/1" not in caplog.text


async def test_playing_but_disconnected_warns(mock_bot, mock_voice_client, caplog):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    mock_voice_client.is_connected.side_effect = [True, False]
    mock_voice_client.is_playing.return_value = True
    with (
        patch("discord.FFmpegPCMAudio"),
        patch("discord.PCMVolumeTransformer"),
        caplog.at_level(logging.WARNING, logger="bot.player"),
    ):
        await p.play_next()
    assert "playing but not connected" in caplog.text


def _vc_with_dave(session, **kw):
    vc = MagicMock()
    vc.is_connected.return_value = True
    vc.is_playing.return_value = True
    vc.encoder = object()
    vc._connection.dave_session = session
    return vc


async def test_voice_state_logged_dave_ready(mock_bot, caplog):
    p = GuildPlayer(mock_bot, 3)
    p.voice_client = _vc_with_dave(MagicMock(ready=True))
    with caplog.at_level(logging.INFO, logger="bot.player"):
        await p._log_voice_state(delay=0)
    assert "Voice state (guild 3)" in caplog.text
    assert "connected=True" in caplog.text and "dave_ready=True" in caplog.text
    assert "DAVE session not ready" not in caplog.text


async def test_voice_state_warns_when_dave_not_ready(mock_bot, caplog):
    p = GuildPlayer(mock_bot, 3)
    p.voice_client = _vc_with_dave(MagicMock(ready=False))
    with caplog.at_level(logging.INFO, logger="bot.player"):
        await p._log_voice_state(delay=0)
    assert "dave_ready=False" in caplog.text
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "Pycord #3442" in warnings[0].getMessage()


async def test_voice_state_missing_attributes_never_raises(mock_bot, caplog):
    p = GuildPlayer(mock_bot, 3)
    p.voice_client = object()  # no is_connected, _connection, encoder...
    with caplog.at_level(logging.INFO, logger="bot.player"):
        await p._log_voice_state(delay=0)
    assert "dave_ready=none" in caplog.text
    p.voice_client = None
    await p._log_voice_state(delay=0)


async def test_voice_state_session_without_ready_attr(mock_bot, caplog):
    p = GuildPlayer(mock_bot, 3)
    p.voice_client = _vc_with_dave(object())
    with caplog.at_level(logging.INFO, logger="bot.player"):
        await p._log_voice_state(delay=0)
    assert "dave_ready=unknown(object)" in caplog.text
    assert "DAVE session not ready" not in caplog.text


async def test_diag_task_started_and_cancelled_on_stop(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, 1)
    p.voice_client = mock_voice_client
    p.enqueue([make_track(1)])
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        await p.play_next()
    task = p._diag_task
    assert task is not None and not task.done()
    await p.stop()
    await asyncio.sleep(0)
    assert task.cancelled() and p._diag_task is None
