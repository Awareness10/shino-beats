"""Performance benchmarks for source resolution pipeline."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

from bot.sources import (
    SPOTIFY_ALBUM_RE,
    SPOTIFY_PLAYLIST_RE,
    SPOTIFY_TRACK_RE,
    YOUTUBE_RE,
    _resolve_spotify_tracks,
    _ytdl_extract,
    resolve,
)

# ---------------------------------------------------------------------------
# Regex matching throughput
# ---------------------------------------------------------------------------


def test_bench_spotify_track_regex(benchmark):
    url = "https://open.spotify.com/track/6rqhFgbbKwnb9MLmUQDhG6"
    benchmark(SPOTIFY_TRACK_RE.search, url)


def test_bench_youtube_regex(benchmark):
    url = "https://youtube.com/watch?v=dQw4w9WgXcQ"
    benchmark(YOUTUBE_RE.search, url)


def test_bench_regex_no_match(benchmark):
    text = "play never gonna give you up"

    def match_all():
        SPOTIFY_TRACK_RE.search(text)
        SPOTIFY_PLAYLIST_RE.search(text)
        SPOTIFY_ALBUM_RE.search(text)
        YOUTUBE_RE.search(text)

    benchmark(match_all)


# ---------------------------------------------------------------------------
# _resolve_spotify_tracks with large playlist
# ---------------------------------------------------------------------------


def test_bench_spotify_playlist_100(benchmark):
    sp = MagicMock()
    items = [
        {"track": {"name": f"Song {i}", "artists": [{"name": f"Artist {i}"}]}}
        for i in range(100)
    ]
    sp.playlist_tracks.return_value = {"items": items}
    url = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"

    result = benchmark(_resolve_spotify_tracks, sp, url)
    assert len(result) == 100


# ---------------------------------------------------------------------------
# _ytdl_extract framework overhead
# ---------------------------------------------------------------------------


@patch("bot.sources.yt_dlp.YoutubeDL")
def test_bench_ytdl_extract(mock_ydl_cls, benchmark):
    info = {"title": "Test Video", "url": "http://example.com/audio.opus"}
    ctx_mgr = MagicMock()
    ctx_mgr.extract_info.return_value = info
    mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=ctx_mgr)
    mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)

    result = benchmark(_ytdl_extract, "test query")
    assert result == info


# ---------------------------------------------------------------------------
# resolve() async end-to-end
# ---------------------------------------------------------------------------


def _make_loop():
    return asyncio.new_event_loop()


@patch("bot.sources._ytdl_extract")
def test_bench_resolve_youtube_url(mock_extract, benchmark):
    mock_extract.return_value = {"title": "Video", "url": "http://example.com/audio.opus"}
    loop = _make_loop()

    def run():
        return loop.run_until_complete(
            resolve("https://youtube.com/watch?v=abc123", loop)
        )

    result = benchmark(run)
    assert len(result) == 1
    loop.close()


@patch("bot.sources._ytdl_extract")
def test_bench_resolve_text_search(mock_extract, benchmark):
    mock_extract.return_value = {"title": "Result", "url": "http://example.com/audio.opus"}
    loop = _make_loop()

    def run():
        return loop.run_until_complete(resolve("never gonna give you up", loop))

    result = benchmark(run)
    assert len(result) == 1
    loop.close()


@patch("bot.sources._ytdl_extract")
@patch("bot.sources._resolve_spotify_tracks")
def test_bench_resolve_spotify_playlist_50(mock_sp_resolve, mock_extract, benchmark):
    queries = [f"Artist {i} - Song {i}" for i in range(50)]
    mock_sp_resolve.return_value = queries
    mock_extract.return_value = {"title": "Song", "url": "http://example.com/audio.opus"}
    sp = MagicMock()
    loop = _make_loop()

    def run():
        return loop.run_until_complete(
            resolve("https://open.spotify.com/playlist/abc123", loop, sp)
        )

    result = benchmark(run)
    assert len(result) == 50
    loop.close()
