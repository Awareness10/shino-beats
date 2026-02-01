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

# --- Regex tests ---


class TestSpotifyTrackRe:
    def test_matches_track_url(self):
        assert SPOTIFY_TRACK_RE.search("https://open.spotify.com/track/abc123")

    def test_extracts_track_id(self):
        m = SPOTIFY_TRACK_RE.search("https://open.spotify.com/track/abc123?si=xxx")
        assert m and m.group(1) == "abc123"

    def test_rejects_playlist_url(self):
        assert not SPOTIFY_TRACK_RE.search("https://open.spotify.com/playlist/abc123")

    def test_rejects_random_text(self):
        assert not SPOTIFY_TRACK_RE.search("hello world")


class TestSpotifyPlaylistRe:
    def test_matches_playlist_url(self):
        assert SPOTIFY_PLAYLIST_RE.search("https://open.spotify.com/playlist/xyz789")

    def test_rejects_track_url(self):
        assert not SPOTIFY_PLAYLIST_RE.search("https://open.spotify.com/track/abc123")


class TestSpotifyAlbumRe:
    def test_matches_album_url(self):
        assert SPOTIFY_ALBUM_RE.search("https://open.spotify.com/album/def456")

    def test_rejects_track_url(self):
        assert not SPOTIFY_ALBUM_RE.search("https://open.spotify.com/track/abc123")


class TestYoutubeRe:
    def test_matches_watch_url(self):
        assert YOUTUBE_RE.search("https://youtube.com/watch?v=abc")

    def test_matches_short_url(self):
        assert YOUTUBE_RE.search("https://youtu.be/abc123")

    def test_rejects_random_text(self):
        assert not YOUTUBE_RE.search("never gonna give you up")


# --- _resolve_spotify_tracks tests ---


class TestResolveSpotifyTracks:
    def test_single_track(self):
        sp = MagicMock()
        sp.track.return_value = {"name": "Song", "artists": [{"name": "Artist"}]}

        result = _resolve_spotify_tracks(sp, "https://open.spotify.com/track/abc123")
        assert result == ["Artist - Song"]
        sp.track.assert_called_once_with("abc123")

    def test_playlist(self):
        sp = MagicMock()
        sp.playlist_tracks.return_value = {
            "items": [
                {"track": {"name": "S1", "artists": [{"name": "A1"}]}},
                {"track": {"name": "S2", "artists": [{"name": "A2"}]}},
                {"track": None},  # deleted track
            ]
        }

        result = _resolve_spotify_tracks(sp, "https://open.spotify.com/playlist/xyz")
        assert result == ["A1 - S1", "A2 - S2"]

    def test_album(self):
        sp = MagicMock()
        sp.album_tracks.return_value = {
            "items": [
                {"name": "T1", "artists": [{"name": "A1"}]},
                {"name": "T2", "artists": [{"name": "A2"}]},
            ]
        }

        result = _resolve_spotify_tracks(sp, "https://open.spotify.com/album/def")
        assert result == ["A1 - T1", "A2 - T2"]

    def test_non_matching_url(self):
        sp = MagicMock()
        result = _resolve_spotify_tracks(sp, "https://example.com")
        assert result == []


# --- _ytdl_extract tests ---


class TestYtdlExtract:
    @patch("bot.sources.yt_dlp.YoutubeDL")
    def test_returns_info(self, mock_ydl_cls):
        info = {"title": "Test", "url": "http://audio.mp3"}
        mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_ydl_cls.return_value.__enter__.return_value.extract_info.return_value = info

        result = _ytdl_extract("test query")
        assert result == info

    @patch("bot.sources.yt_dlp.YoutubeDL")
    def test_returns_none_when_no_info(self, mock_ydl_cls):
        mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_ydl_cls.return_value.__enter__.return_value.extract_info.return_value = None

        assert _ytdl_extract("bad query") is None

    @patch("bot.sources.yt_dlp.YoutubeDL")
    def test_unwraps_entries(self, mock_ydl_cls):
        first = {"title": "First", "url": "http://first.mp3"}
        info = {"entries": [first, {"title": "Second"}]}
        mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_ydl_cls.return_value.__enter__.return_value.extract_info.return_value = info

        assert _ytdl_extract("search") == first

    @patch("bot.sources.yt_dlp.YoutubeDL")
    def test_empty_entries_returns_none(self, mock_ydl_cls):
        info = {"entries": []}
        mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=MagicMock())
        mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_ydl_cls.return_value.__enter__.return_value.extract_info.return_value = info

        assert _ytdl_extract("empty search") is None


# --- resolve() async tests ---


class TestResolve:
    def _run(self, coro):
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    @patch("bot.sources._ytdl_extract")
    def test_youtube_url_passed_directly(self, mock_extract):
        mock_extract.return_value = {"title": "Video", "url": "http://audio.mp3"}
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(
            resolve("https://youtube.com/watch?v=abc", loop)
        )
        loop.close()

        assert len(tracks) == 1
        assert tracks[0].title == "Video"
        # Should be called with the URL directly (not ytsearch1: prefixed)
        mock_extract.assert_called_once_with("https://youtube.com/watch?v=abc")

    @patch("bot.sources._ytdl_extract")
    def test_text_query_prepends_ytsearch(self, mock_extract):
        mock_extract.return_value = {"title": "Result", "url": "http://audio.mp3"}
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(resolve("never gonna give", loop))
        loop.close()

        assert len(tracks) == 1
        mock_extract.assert_called_once_with("ytsearch1:never gonna give")

    @patch("bot.sources._ytdl_extract")
    @patch("bot.sources._resolve_spotify_tracks")
    def test_spotify_url_with_client(self, mock_sp_resolve, mock_extract):
        mock_sp_resolve.return_value = ["Artist - Song"]
        mock_extract.return_value = {"title": "Artist - Song", "url": "http://audio.mp3"}
        sp = MagicMock()
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(
            resolve("https://open.spotify.com/track/abc", loop, sp)
        )
        loop.close()

        assert len(tracks) == 1
        assert tracks[0].title == "Artist - Song"
        assert tracks[0].original_query == "Artist - Song"

    @patch("bot.sources._ytdl_extract")
    def test_spotify_url_without_client_falls_through_to_search(self, mock_extract):
        """Without a Spotify client, Spotify URLs are treated as text queries."""
        mock_extract.return_value = {"title": "Result", "url": "http://audio.mp3"}
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(
            resolve("https://open.spotify.com/track/abc", loop, None)
        )
        loop.close()

        # Falls through to YouTube search path
        assert len(tracks) == 1
        mock_extract.assert_called_once_with(
            "ytsearch1:https://open.spotify.com/track/abc"
        )

    @patch("bot.sources._ytdl_extract")
    def test_no_url_in_result_returns_empty(self, mock_extract):
        mock_extract.return_value = {"title": "No URL"}  # missing "url" key
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(resolve("test", loop))
        loop.close()

        assert tracks == []

    @patch("bot.sources._ytdl_extract")
    def test_extract_returns_none(self, mock_extract):
        mock_extract.return_value = None
        loop = asyncio.new_event_loop()

        tracks = loop.run_until_complete(resolve("test", loop))
        loop.close()

        assert tracks == []
