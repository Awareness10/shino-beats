<p align="center">
  <a href="https://github.com/awareness10/shino-beats">
    <img src="assets/banner.png">
  </a>
</p>   

# shino-beats

A Discord music bot with YouTube and Spotify support, built with Python.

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

## License

MIT

---

Made by [Awareness10](https://github.com/Awareness10)
