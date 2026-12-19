<p align="center">
  <a href="https://github.com/awareness10/shino-beats">
    <img src="assets/banner.png">
  </a>
</p>   

# shino-beats

A Discord music bot with YouTube and Spotify support, built with Python.

<p align="center">

[![CI](https://github.com/Awareness10/shino-beats/actions/workflows/ci.yml/badge.svg)](https://github.com/Awareness10/shino-beats/actions/workflows/ci.yml)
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
- Dynamic-range compression for consistent volume across tracks
- Auto-disconnect after 60 seconds of idle

## Requirements

- Python 3.12+
- [uv](https://github.com/astral-sh/uv)
- FFmpeg
- libopus (bundled on Windows)

### Install FFmpeg and libopus

| OS | FFmpeg | libopus |
|----|--------|---------|
| Windows | `winget install ffmpeg` or `choco install ffmpeg` | bundled with py-cord |
| macOS | `brew install ffmpeg` | `brew install opus` |
| Debian/Ubuntu | `apt install ffmpeg` | `apt install libopus0` |
| Fedora | `dnf install ffmpeg` | `dnf install opus` |
| Arch | `pacman -S ffmpeg` | `pacman -S opus` |
| FreeBSD | `pkg install ffmpeg` | `pkg install opus` |

## Setup

```bash
git clone https://github.com/Awareness10/shino-beats.git
cd shino-beats
uv sync
```

Optional: install uvloop for a faster event loop on Linux/macOS/BSD (skipped on Windows):

```bash
uv sync --extra speed
```

### Configuration

The Discord token and Spotify credentials can come from the environment or a config file.
Environment variables win over config values.

| Setting | Environment | Config key |
|---------|-------------|------------|
| Discord token | `DISCORD_TOKEN` | `token` |
| Spotify client id | `SPOTIFY_CLIENT_ID` | `spotify_client_id` |
| Spotify client secret | `SPOTIFY_CLIENT_SECRET` | `spotify_client_secret` |

Example `bot_config.json`:

```json
{
  "token": "your-discord-bot-token",
  "spotify_client_id": "optional",
  "spotify_client_secret": "optional"
}
```

The config file is searched in this order (first match wins):

1. `--config PATH`
2. `SHINO_BEATS_CONFIG` environment variable
3. `./bot_config.json` (current directory)
4. `bot_config.json` next to `main.py`
5. The user config directory: `%APPDATA%\shino-beats` (Windows),
   `~/Library/Application Support/shino-beats` (macOS), `$XDG_CONFIG_HOME/shino-beats`
   or `~/.config/shino-beats` (Linux/BSD)

Use `--env-file PATH` to load `KEY=VALUE` lines (for example `DISCORD_TOKEN=...`) from a
`.env`-style file before the config is resolved. Existing environment variables are not overridden.

Other environment variables: `FFMPEG_PATH`, `OPUS_LIBRARY`, `SHINO_LOG_LEVEL`.

## Usage

```bash
uv run shino-beats            # or: uv run python main.py
uv run shino-beats --check    # verify ffmpeg, opus, PyNaCl and the token
```

```
shino-beats [run|check] [--config PATH] [--env-file PATH]
            [--log-level {DEBUG,INFO,WARNING,ERROR}] [--ffmpeg PATH] [--opus PATH]
            [--no-uvloop] [--check] [--online] [--version]
```

| Flag | Description |
|------|-------------|
| `run` / `check` | Subcommand. `run` is the default |
| `--config PATH` | Path to `bot_config.json` |
| `--env-file PATH` | Load environment variables from a file first |
| `--log-level LEVEL` | `DEBUG`, `INFO`, `WARNING` or `ERROR` (default: `SHINO_LOG_LEVEL` or `INFO`) |
| `--ffmpeg PATH` | FFmpeg executable (default: `FFMPEG_PATH`, then `PATH`) |
| `--opus PATH` | libopus library (default: `OPUS_LIBRARY`, then system lookup) |
| `--no-uvloop` | Do not use uvloop even if installed |
| `--check` | Same as the `check` subcommand |
| `--online` | With `--check`, also log in to Discord and disconnect |
| `--version` | Print the version and exit |

`--check` prints one `[OK]` or `[FAIL]` line per check. Exit codes: 0 success, 1 a check failed
or a runtime error, 2 usage or configuration error.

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
uv run ruff check .      # lint
```

## License

Licensed under the [MIT License](LICENSE). See the LICENSE file for details.

---

Made by [Awareness10](https://github.com/Awareness10)
