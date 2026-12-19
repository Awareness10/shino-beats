from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from bot.player import GuildPlayer
from tests.conftest import make_track

scenarios("../features/player.feature")


@pytest.fixture
def player(mock_bot):
    return GuildPlayer(mock_bot, guild_id=1)


@pytest.fixture
def context():
    """Shared state between steps."""
    return {}


# --- Given ---


@given("an empty player", target_fixture="player")
def empty_player(mock_bot):
    return GuildPlayer(mock_bot, guild_id=1)


@given("a player with 3 queued tracks", target_fixture="player")
def player_with_3_tracks(mock_bot, mock_voice_client, context):
    p = GuildPlayer(mock_bot, guild_id=1)
    p.voice_client = mock_voice_client
    tracks = [make_track(i) for i in range(1, 4)]
    context["first_track"] = tracks[0]
    p.enqueue(tracks)
    return p


@given("a disconnected player with 2 queued tracks", target_fixture="player")
def disconnected_player(mock_bot):
    p = GuildPlayer(mock_bot, guild_id=1)
    p.enqueue([make_track(1), make_track(2)])
    return p


@given("a playing player with 2 queued tracks", target_fixture="player")
def playing_player_with_queue(mock_bot, mock_voice_client, context):
    p = GuildPlayer(mock_bot, guild_id=1)
    p.voice_client = mock_voice_client
    mock_voice_client.is_playing.return_value = True
    p.current = make_track(0)
    context["current_track"] = p.current
    p.enqueue([make_track(1), make_track(2)])
    return p


@given("a playing player", target_fixture="player")
def playing_player(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, guild_id=1)
    p.voice_client = mock_voice_client
    mock_voice_client.is_playing.return_value = True
    p.current = make_track(1)
    return p


@given("a paused player", target_fixture="player")
def paused_player(mock_bot, mock_voice_client):
    p = GuildPlayer(mock_bot, guild_id=1)
    p.voice_client = mock_voice_client
    mock_voice_client.is_playing.return_value = False
    mock_voice_client.is_paused.return_value = True
    p.current = make_track(1)
    return p


# --- When ---


@when(parsers.parse("I enqueue {count:d} track"), target_fixture="enqueue_result")
@when(parsers.parse("I enqueue {count:d} tracks"), target_fixture="enqueue_result")
def enqueue_tracks(player, count):
    tracks = [make_track(i) for i in range(1, count + 1)]
    return player.enqueue(tracks)


@when("play_next is called")
def call_play_next(player, loop):
    with patch("discord.FFmpegPCMAudio"), patch("discord.PCMVolumeTransformer"):
        loop.run_until_complete(player.play_next())


@when("skip is called", target_fixture="skip_result")
def call_skip(player, loop, context):
    result = loop.run_until_complete(player.skip())
    context["skip_result"] = result
    return result


@when("stop is called")
def call_stop(player, loop):
    loop.run_until_complete(player.stop())


@when("pause is called", target_fixture="pause_result")
def call_pause(player):
    return player.pause()


@when("resume is called", target_fixture="resume_result")
def call_resume(player):
    return player.resume()


# --- Then ---


@then(parsers.parse("the queue has {count:d} item"))
@then(parsers.parse("the queue has {count:d} items"))
def queue_has_count(player, count):
    assert len(player.queue) == count


@then("current track is the first queued track")
def current_is_first(player, context):
    assert player.current == context["first_track"]


@then("current track is None")
def current_is_none(player):
    assert player.current is None


@then("idle timer is started")
def idle_started(player):
    assert player._idle_task is not None


@then("the skipped track is returned")
def skipped_returned(context):
    assert context["skip_result"] is not None
    assert context["skip_result"] == context["current_track"]


@then("play_next is triggered")
def play_next_triggered(player, mock_voice_client):
    # skip calls voice_client.stop() which triggers after callback
    mock_voice_client.stop.assert_called()


@then("the queue is empty")
def queue_empty(player):
    assert len(player.queue) == 0


@then("the voice client is disconnected")
def vc_disconnected(player):
    assert player.voice_client is None


@then("pause returns true")
def pause_true(pause_result):
    assert pause_result is True


@then("the voice client is paused")
def vc_paused(mock_voice_client):
    mock_voice_client.pause.assert_called_once()


@then("resume returns true")
def resume_true(resume_result):
    assert resume_result is True


@then("the voice client is resumed")
def vc_resumed(mock_voice_client):
    mock_voice_client.resume.assert_called_once()
