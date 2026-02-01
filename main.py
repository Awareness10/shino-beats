from __future__ import annotations

import json
import logging
import os

import discord

from bot.music_cog import Music
from bot.sources import _create_spotify

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    # Load Discord token from bot_config.json
    config_path = os.path.join(os.path.dirname(__file__), "bot_config.json")
    with open(config_path) as f:
        config = json.load(f)

    token = config["token"]

    # Optional: Spotify credentials from environment
    spotify = None
    sp_id = os.environ.get("SPOTIFY_CLIENT_ID")
    sp_secret = os.environ.get("SPOTIFY_CLIENT_SECRET")
    if sp_id and sp_secret:
        spotify = _create_spotify(sp_id, sp_secret)
        log.info("Spotify integration enabled.")
    else:
        log.info("No Spotify credentials found. Spotify links won't be resolved.")

    intents = discord.Intents.default()
    intents.message_content = True
    bot = discord.Bot(intents=intents)

    bot.add_cog(Music(bot, spotify))

    @bot.event
    async def on_ready() -> None:
        if bot.user:
            log.info("Logged in as %s (ID: %s)", bot.user, bot.user.id)
        log.info("Guilds: %d", len(bot.guilds))

    bot.run(token)


if __name__ == "__main__":
    main()
