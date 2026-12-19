from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

import pytest
import spotipy
import yt_dlp

from bot.errors import ResolveError
from bot.sources import (
    SPOTIFY_ALBUM_RE,
    SPOTIFY_PLAYLIST_RE,
    SPOTIFY_TRACK_RE,
    YDL_OPTS,
    YOUTUBE_RE,
    Track,
    _info_to_track,
    _resolve_spotify_tracks,
    _spotify_query,
    _ytdl_extract,
    resolve,
    set_ytdl_cache_dir,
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


@pytest.fixture
def ydl_mock():
    """Patch YoutubeDL; returns the mock whose extract_info.return_value tests set."""
    with patch("bot.sources.yt_dlp.YoutubeDL") as mock_ydl_cls:
        ydl = MagicMock()
        mock_ydl_cls.return_value.__enter__ = MagicMock(return_value=ydl)
        mock_ydl_cls.return_value.__exit__ = MagicMock(return_value=False)
        yield ydl


class TestYtdlExtract:
    def test_returns_info(self, ydl_mock):
        info = {"title": "Test", "url": "http://audio.mp3"}
        ydl_mock.extract_info.return_value = info

        assert _ytdl_extract("test query") == info

    def test_returns_none_when_no_info(self, ydl_mock):
        ydl_mock.extract_info.return_value = None

        assert _ytdl_extract("bad query") is None

    def test_unwraps_entries(self, ydl_mock):
        first = {"title": "First", "url": "http://first.mp3"}
        ydl_mock.extract_info.return_value = {"entries": [first, {"title": "Second"}]}

        assert _ytdl_extract("search") == first

    def test_empty_entries_returns_none(self, ydl_mock):
        ydl_mock.extract_info.return_value = {"entries": []}

        assert _ytdl_extract("empty search") is None


class TestSpotifyQuery:
    def test_normal(self):
        assert _spotify_query({"name": "Song", "artists": [{"name": "Artist"}]}) == "Artist - Song"

    def test_empty_artists(self):
        assert _spotify_query({"name": "Song", "artists": []}) == "Song"

    def test_none(self):
        assert _spotify_query(None) is None

    def test_missing_name(self):
        assert _spotify_query({"artists": [{"name": "A"}]}) is None


class TestInfoToTrack:
    def test_builds_track(self):
        t = _info_to_track({"title": "T", "url": "u"}, "q", "fb")
        assert t == Track(title="T", url="u", original_query="q")

    def test_fallback_title(self):
        t = _info_to_track({"url": "u"}, "q", "fb")
        assert t is not None and t.title == "fb"

    def test_none_without_url(self):
        assert _info_to_track({"title": "T"}, "q", "fb") is None
        assert _info_to_track(None, "q", "fb") is None


class TestSetYtdlCacheDir:
    def test_sets_and_disables(self, tmp_path):
        old = YDL_OPTS.get("cachedir")
        try:
            set_ytdl_cache_dir(tmp_path)
            assert YDL_OPTS["cachedir"] == str(tmp_path)
            set_ytdl_cache_dir(None)
            assert YDL_OPTS["cachedir"] is False
        finally:
            if old is None:
                YDL_OPTS.pop("cachedir", None)
            else:
                YDL_OPTS["cachedir"] = old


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

    @patch("bot.sources._ytdl_extract")
    def test_download_error_returns_empty(self, mock_extract):
        mock_extract.side_effect = yt_dlp.utils.DownloadError("boom")

        assert self._run(resolve("test")) == []

    @patch("bot.sources._ytdl_extract")
    @patch("bot.sources._resolve_spotify_tracks")
    def test_spotify_exception_raises_resolve_error(self, mock_sp_resolve, mock_extract):
        mock_sp_resolve.side_effect = spotipy.SpotifyException(404, -1, "nope")

        with pytest.raises(ResolveError, match="Couldn't read that Spotify link."):
            self._run(resolve("https://open.spotify.com/track/abc", None, MagicMock()))
        mock_extract.assert_not_called()

    @patch("bot.sources._ytdl_extract")
    def test_spotify_playlist_skips_none_track_and_failed_extract(self, mock_extract):
        sp = MagicMock()
        sp.playlist_tracks.return_value = {
            "items": [
                {"track": {"name": "S1", "artists": [{"name": "A1"}]}},
                {"track": None},
                {"track": {"name": "S2", "artists": [{"name": "A2"}]}},
            ]
        }
        mock_extract.side_effect = [
            {"title": "A1 - S1", "url": "http://1"},
            yt_dlp.utils.DownloadError("fail"),
        ]

        tracks = self._run(resolve("https://open.spotify.com/playlist/xyz", None, sp))

        assert [t.original_query for t in tracks] == ["A1 - S1"]

    @patch("bot.sources._ytdl_extract")
    def test_spotify_album(self, mock_extract):
        sp = MagicMock()
        sp.album_tracks.return_value = {
            "items": [
                {"name": "T1", "artists": [{"name": "A1"}]},
                {"name": "T2", "artists": [{"name": "A2"}]},
            ]
        }
        mock_extract.side_effect = lambda q: {"title": q, "url": f"http://{q}"}

        tracks = self._run(resolve("https://open.spotify.com/album/def", None, sp))

        assert [t.title for t in tracks] == ["A1 - T1", "A2 - T2"]
