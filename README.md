<p align="center">
  <a href="https://github.com/awareness10/shino-beats">
    <img src="assets/banner.png">
  </a>
</p>   

# shino-beats

A Discord music bot with YouTube and Spotify support, built with Python.

<p align="center">

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Discord](https://img.shields.io/badge/Discord-5865F2?style=flat&logo=discord&logoColor=white)]()
[![Windows](https://img.shields.io/badge/Windows-0078D6?style=flat&logo=windows&logoColor=white)]()
[![Linux](https://img.shields.io/badge/Linux-FCC624?style=flat&logo=linux&logoColor=black)]()
[![macOS](https://img.shields.io/badge/macOS-000000?style=flat&logo=apple&logoColor=white)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
</p>

## Features

- Play music from YouTube URLs, Spotify URLs (tracks, playlists, albums), or search queries
- Per-server queue with skip, pause, resume, and stop controls
- EBU R128 loudness normalization for consistent volume across tracks
- Auto-disconnect after 60 seconds of idle

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv)
- FFmpeg installed and available in PATH

## Setup

```bash
git clone https://github.com/Awareness10/shino-beats.git
cd shino-beats
uv sync
```

Create `bot_config.json`:

```json
{
  "token": "your-discord-bot-token",
  "channel_id": 0
}
```

For Spotify support, set environment variables:

```bash
export SPOTIFY_CLIENT_ID="your-client-id"
export SPOTIFY_CLIENT_SECRET="your-client-secret"
```

## Usage

```bash
uv run python main.py
```

### Commands

| Command | Description |
|---------|-------------|
| `/play <query>` | Play from a URL or search query |
| `/skip` | Skip the current track |
| `/stop` | Stop playback and clear the queue |
| `/pause` | Pause the current track |
| `/resume` | Resume playback |
| `/queue` | Show the current queue |
| `/np` | Show the currently playing track |

## Development

```bash
uv sync                  # install deps (including dev)
uv run pytest tests/ -v  # run tests
uvx ruff check .         # lint
```

## License

Licensed under the [MIT License](LICENSE). See the LICENSE file for details.

---

Made by [Awareness10](https://github.com/Awareness10)
