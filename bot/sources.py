from __future__ import annotations

import asyncio
import functools
import re
from dataclasses import dataclass

import spotipy
import yt_dlp
from spotipy.oauth2 import SpotifyClientCredentials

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


@dataclass
class Track:
    title: str
    url: str  # direct audio stream URL
    original_query: str


def _create_spotify(client_id: str, client_secret: str) -> spotipy.Spotify:
    return spotipy.Spotify(
        auth_manager=SpotifyClientCredentials(
            client_id=client_id, client_secret=client_secret
        )
    )


def _resolve_spotify_tracks(sp: spotipy.Spotify, url: str) -> list[str]:
    """Return list of 'artist - title' search queries from a Spotify URL."""
    queries: list[str] = []

    if m := SPOTIFY_TRACK_RE.search(url):
        track = sp.track(m.group(1))
        if track:
            artist = track["artists"][0]["name"]
            queries.append(f"{artist} - {track['name']}")

    elif m := SPOTIFY_PLAYLIST_RE.search(url):
        results = sp.playlist_tracks(m.group(1))
        if results:
            for item in results["items"]:
                track = item["track"]
                if track:
                    artist = track["artists"][0]["name"]
                    queries.append(f"{artist} - {track['name']}")

    elif m := SPOTIFY_ALBUM_RE.search(url):
        results = sp.album_tracks(m.group(1))
        if results:
            for track in results["items"]:
                artist = track["artists"][0]["name"]
                queries.append(f"{artist} - {track['name']}")

    return queries


def _ytdl_extract(query: str) -> dict[str, object] | None:
    with yt_dlp.YoutubeDL(YDL_OPTS) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(query, download=False)
        if not info:
            return None
        if "entries" in info:
            entries = list(info["entries"])
            info = entries[0] if entries else None
        return info  # type: ignore[return-value]


async def resolve(
    query: str,
    loop: asyncio.AbstractEventLoop,
    spotify: spotipy.Spotify | None = None,
) -> list[Track]:
    """Resolve a user query into a list of playable Tracks."""
    tracks: list[Track] = []

    # Spotify URL -> list of search queries -> YouTube
    if "spotify.com" in query and spotify:
        search_queries = await loop.run_in_executor(
            None, functools.partial(_resolve_spotify_tracks, spotify, query)
        )
        for sq in search_queries:
            info = await loop.run_in_executor(
                None, functools.partial(_ytdl_extract, sq)
            )
            if info and info.get("url"):
                tracks.append(
                    Track(
                        title=str(info.get("title", sq)),
                        url=str(info["url"]),
                        original_query=sq,
                    )
                )
        return tracks

    # YouTube URL or text search -> YouTube directly
    if YOUTUBE_RE.search(query):
        search = query
    else:
        search = f"ytsearch1:{query}"

    info = await loop.run_in_executor(
        None, functools.partial(_ytdl_extract, search)
    )
    if info and info.get("url"):
        tracks.append(
            Track(title=str(info.get("title", query)), url=str(info["url"]), original_query=query)
        )

    return tracks
