from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.sources import Track


@pytest.fixture
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_bot(event_loop):
    bot = MagicMock()
    bot.loop = event_loop
    return bot


@pytest.fixture
def mock_voice_client():
    vc = MagicMock()
    vc.is_connected.return_value = True
    vc.is_playing.return_value = False
    vc.is_paused.return_value = False
    vc.play = MagicMock()
    vc.stop = MagicMock()
    vc.pause = MagicMock()
    vc.resume = MagicMock()
    vc.disconnect = AsyncMock()
    vc.encoder = MagicMock()
    return vc


def make_track(n: int = 1) -> Track:
    return Track(title=f"Track {n}", url=f"http://example.com/{n}", original_query=f"query {n}")


@pytest.fixture
def track_factory():
    return make_track
