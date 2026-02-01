from __future__ import annotations

import discord
import spotipy
from discord.ext import commands

from bot.player import get_player
from bot.sources import resolve


class Music(commands.Cog):
    def __init__(self, bot: discord.Bot, spotify: spotipy.Spotify | None) -> None:
        self.bot = bot
        self.spotify = spotify

    @discord.slash_command(description="Play a song from YouTube, Spotify, or a search query")
    async def play(self, ctx: discord.ApplicationContext, query: str) -> None:
        if not ctx.author.voice or not ctx.author.voice.channel:
            await ctx.respond("You need to be in a voice channel.", ephemeral=True)
            return

        await ctx.defer()

        player = get_player(self.bot, ctx.guild_id)
        await player.connect(ctx.author.voice.channel)

        tracks = await resolve(query, self.bot.loop, self.spotify)
        if not tracks:
            await ctx.followup.send("No results found.")
            return

        count = player.enqueue(tracks)

        if not player.current:
            await player.play_next()
            now = player.current
            msg = f"Now playing: **{now.title}**" if now else "Now playing"
            if count > 1:
                msg += f"\nand queued {count - 1} more track(s)"
        else:
            if count == 1:
                msg = f"Queued: **{tracks[0].title}**"
            else:
                msg = f"Queued **{count}** tracks"

        await ctx.followup.send(msg)

    @discord.slash_command(description="Skip the current track")
    async def skip(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)
        skipped = await player.skip()
        if skipped:
            await ctx.respond(f"Skipped: **{skipped.title}**")
        else:
            await ctx.respond("Nothing is playing.", ephemeral=True)

    @discord.slash_command(description="Stop playback and clear the queue")
    async def stop(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)
        await player.stop()
        await ctx.respond("Stopped and disconnected.")

    @discord.slash_command(description="Pause playback")
    async def pause(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)
        if player.pause():
            await ctx.respond("Paused.")
        else:
            await ctx.respond("Nothing to pause.", ephemeral=True)

    @discord.slash_command(description="Resume playback")
    async def resume(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)
        if player.resume():
            await ctx.respond("Resumed.")
        else:
            await ctx.respond("Nothing to resume.", ephemeral=True)

    @discord.slash_command(description="Show the current queue")
    async def queue(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)

        if not player.current and not player.queue:
            await ctx.respond("Queue is empty.", ephemeral=True)
            return

        embed = discord.Embed(title="Music Queue", color=discord.Color.blurple())

        if player.current:
            embed.add_field(name="Now Playing", value=player.current.title, inline=False)

        if player.queue:
            upcoming = "\n".join(
                f"`{i+1}.` {t.title}" for i, t in enumerate(list(player.queue)[:10])
            )
            remaining = len(player.queue) - 10
            if remaining > 0:
                upcoming += f"\n... and {remaining} more"
            embed.add_field(name="Up Next", value=upcoming, inline=False)

        await ctx.respond(embed=embed)

    @discord.slash_command(name="np", description="Show what's currently playing")
    async def now_playing(self, ctx: discord.ApplicationContext) -> None:
        player = get_player(self.bot, ctx.guild_id)
        if player.current:
            embed = discord.Embed(
                title="Now Playing",
                description=player.current.title,
                color=discord.Color.green(),
            )
            await ctx.respond(embed=embed)
        else:
            await ctx.respond("Nothing is playing.", ephemeral=True)
