from __future__ import annotations

import asyncio
import functools
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
import spotipy
import yt_dlp
from spotipy.oauth2 import SpotifyClientCredentials

from bot.errors import ResolveError

log = logging.getLogger(__name__)

SPOTIFY_TRACK_RE = re.compile(r"open\.spotify\.com/track/([a-zA-Z0-9]+)")
SPOTIFY_PLAYLIST_RE = re.compile(r"open\.spotify\.com/playlist/([a-zA-Z0-9]+)")
SPOTIFY_ALBUM_RE = re.compile(r"open\.spotify\.com/album/([a-zA-Z0-9]+)")
YOUTUBE_RE = re.compile(r"(youtube\.com/watch|youtu\.be/)")

YDL_OPTS = {
    # Prefer opus (YouTube's native format, Discord's native codec) at highest quality.
    # Falls back to best available audio if opus isn't available.
    "format": "bestaudio[acodec=opus]/bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch1",
}

FFMPEG_OPTS = {
    "before_options": (
        "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
        " -probesize 10M -analyzeduration 10M"
    ),
    # Resample to 48kHz stereo (Discord native rate).
    # Volume filter with mild compression instead of real-time loudnorm,
    # which can cause micro-cuts due to lack of lookahead in streaming mode.
    "options": "-vn -af acompressor=threshold=-20dB:ratio=3:attack=5:release=50,volume=0.8",
}


def set_ytdl_cache_dir(path: Path | None) -> None:
    """Point yt-dlp's cache at `path`, or disable caching if None."""
    YDL_OPTS["cachedir"] = str(path) if path else False


@dataclass
class Track:
    title: str
    url: str  # direct audio stream URL
    original_query: str


def _create_spotify(client_id: str, client_secret: str) -> spotipy.Spotify:
    return spotipy.Spotify(
        auth_manager=SpotifyClientCredentials(client_id=client_id, client_secret=client_secret)
    )


def _spotify_query(track: Mapping[str, Any] | None) -> str | None:
    """Return 'Artist - Title' for a Spotify track dict, or None if unusable."""
    if not track or not track.get("name"):
        return None
    artists = track["artists"] if "artists" in track else []
    if artists:
        return f"{artists[0]['name']} - {track['name']}"
    return str(track["name"])


def _resolve_spotify_tracks(sp: spotipy.Spotify, url: str) -> list[str]:
    """Return list of 'artist - title' search queries from a Spotify URL."""
    raw: list[Mapping[str, Any] | None] = []

    if m := SPOTIFY_TRACK_RE.search(url):
        raw.append(sp.track(m.group(1)))

    elif m := SPOTIFY_PLAYLIST_RE.search(url):
        results = sp.playlist_tracks(m.group(1))
        if results:
            raw.extend(item.get("track") for item in results["items"])

    elif m := SPOTIFY_ALBUM_RE.search(url):
        results = sp.album_tracks(m.group(1))
        if results:
            raw.extend(results["items"])

    queries = (_spotify_query(t) for t in raw)
    return [q for q in queries if q]


def _ytdl_extract(query: str) -> dict[str, Any] | None:
    with yt_dlp.YoutubeDL(YDL_OPTS) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(query, download=False)
        if not info:
            return None
        if "entries" in info:
            entries = list(info["entries"])
            info = entries[0] if entries else None
        return info  # type: ignore[return-value]


def _info_to_track(info: Mapping[str, Any] | None, query: str, fallback_title: str) -> Track | None:
    """Build a Track from yt-dlp info, or None if there is no stream URL."""
    if not info or not info.get("url"):
        return None
    return Track(
        title=str(info.get("title", fallback_title)),
        url=str(info["url"]),
        original_query=query,
    )


async def _extract(loop: asyncio.AbstractEventLoop, search: str) -> dict[str, Any] | None:
    """Run _ytdl_extract in the executor; yt-dlp failures become None."""
    try:
        return await loop.run_in_executor(None, functools.partial(_ytdl_extract, search))
    except (yt_dlp.utils.DownloadError, yt_dlp.utils.ExtractorError) as e:
        log.warning("yt-dlp failed for %r: %s", search, e)
        return None


async def resolve(
    query: str,
    loop: asyncio.AbstractEventLoop | None = None,
    spotify: spotipy.Spotify | None = None,
) -> list[Track]:
    """Resolve a user query into a list of playable Tracks.

    Raises ResolveError if a Spotify link cannot be read.
    """
    if loop is None:
        loop = asyncio.get_running_loop()
    tracks: list[Track] = []

    # Spotify URL -> list of search queries -> YouTube
    if "spotify.com" in query and spotify:
        try:
            search_queries = await loop.run_in_executor(
                None, functools.partial(_resolve_spotify_tracks, spotify, query)
            )
        except (spotipy.SpotifyException, requests.RequestException) as e:
            log.warning("Spotify lookup failed for %r: %s", query, e)
            raise ResolveError("Couldn't read that Spotify link.") from e
        for sq in search_queries:
            track = _info_to_track(await _extract(loop, sq), sq, sq)
            if track:
                tracks.append(track)
            else:
                log.warning("Skipping unresolved Spotify track %r", sq)
        return tracks

    # YouTube URL or text search -> YouTube directly
    search = query if YOUTUBE_RE.search(query) else f"ytsearch1:{query}"
    track = _info_to_track(await _extract(loop, search), query, query)
    return [track] if track else []
