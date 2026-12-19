from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from bot.errors import ConfigError
from bot.platform import user_config_dir

CONFIG_NAME = "bot_config.json"
ENV_CONFIG = "SHINO_BEATS_CONFIG"


@dataclass(frozen=True)
class Settings:
    token: str
    spotify_client_id: str | None
    spotify_client_secret: str | None
    config_path: Path | None


def _parse_env_line(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line[len("export ") :].lstrip()
    key, sep, value = line.partition("=")
    key = key.strip()
    if not sep or not key:
        return None
    value = value.strip()
    if value[:1] in ("'", '"'):
        quote = value[0]
        end = value.find(quote, 1)
        value = value[1:end] if end != -1 else value[1:]
    else:
        # Unquoted: strip trailing comment introduced by whitespace + '#'.
        for i, ch in enumerate(value):
            if ch == "#" and i > 0 and value[i - 1].isspace():
                value = value[:i].rstrip()
                break
    return key, value


def load_env_file(path: Path, *, override: bool = False) -> dict[str, str]:
    """Parse a KEY=VALUE file into os.environ; return the values that were applied."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"Cannot read env file {path}: {e}") from e
    applied: dict[str, str] = {}
    for line in text.splitlines():
        parsed = _parse_env_line(line)
        if parsed is None:
            continue
        key, value = parsed
        if key in os.environ and not override:
            continue
        os.environ[key] = value
        applied[key] = value
    return applied


def _user_config_file() -> Path:
    return user_config_dir() / CONFIG_NAME


def find_config(explicit: Path | None) -> Path | None:
    """Locate the config file; an explicit path is returned as-is (must exist)."""
    if explicit is not None:
        return explicit
    if env := os.environ.get(ENV_CONFIG):
        return Path(env)
    candidates = [
        Path.cwd() / CONFIG_NAME,
        Path(__file__).resolve().parent.parent / CONFIG_NAME,
        _user_config_file(),
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _read_config(path: Path) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"Cannot read config file {path}: {e}") from e
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ConfigError(
            f"Invalid JSON in {path} (line {e.lineno}, column {e.colno}): {e.msg}"
        ) from e
    if not isinstance(data, dict):
        raise ConfigError(f"Config file {path} must contain a JSON object.")
    return data


def _str_or_none(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def load_settings(config_path: Path | None, env: Mapping[str, str] = os.environ) -> Settings:
    """Build Settings; env vars take precedence over config file values."""
    path = find_config(config_path)
    data: dict[str, object] = _read_config(path) if path else {}

    token = _str_or_none(env.get("DISCORD_TOKEN")) or _str_or_none(data.get("token"))
    if not token:
        where = f" (config: {path})" if path else " (no config file found)"
        raise ConfigError(f"No Discord token. Set DISCORD_TOKEN or 'token' in config{where}.")

    return Settings(
        token=token,
        spotify_client_id=_str_or_none(env.get("SPOTIFY_CLIENT_ID"))
        or _str_or_none(data.get("spotify_client_id")),
        spotify_client_secret=_str_or_none(env.get("SPOTIFY_CLIENT_SECRET"))
        or _str_or_none(data.get("spotify_client_secret")),
        config_path=path,
    )
