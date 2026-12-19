# NOTE: no `from __future__ import annotations` here; py-cord inspects the real
# annotation objects of slash commands to build their options.

import asyncio
import logging

import discord
import spotipy
from discord.ext import commands

from bot.errors import ResolveError
from bot.player import GuildPlayer, PlayerManager
from bot.sources import Track, resolve

log = logging.getLogger(__name__)


class Music(commands.Cog):
    def __init__(
        self,
        bot: discord.Bot,
        spotify: spotipy.Spotify | None,
        players: PlayerManager | None = None,
    ) -> None:
        self.bot = bot
        self.spotify = spotify
        self.players = players if players is not None else PlayerManager(bot)
        self._tasks: set[asyncio.Task] = set()

    def _player(self, ctx: discord.ApplicationContext) -> GuildPlayer:
        gid = ctx.guild_id
        if gid is None:
            raise commands.NoPrivateMessage
        return self.players.get(gid)

    @staticmethod
    def _voice_channel(
        ctx: discord.ApplicationContext,
    ) -> discord.VoiceChannel | discord.StageChannel | None:
        author = ctx.author
        if not isinstance(author, discord.Member) or not author.voice or not author.voice.channel:
            return None
        return author.voice.channel

    async def _ensure_connected(
        self,
        ctx: discord.ApplicationContext,
        player: GuildPlayer,
        channel: discord.VoiceChannel | discord.StageChannel,
    ) -> bool:
        try:
            await player.connect(channel)
        except discord.Forbidden:
            msg = "I don't have permission to join that voice channel."
        except TimeoutError:
            msg = "Timed out while joining the voice channel."
        except discord.ClientException as e:
            log.warning("Voice connect failed: %s", e)
            msg = "Couldn't join the voice channel."
        else:
            return True
        await ctx.followup.send(msg)
        return False

    @staticmethod
    def _play_message(
        started: Track | None, tracks: list[Track], count: int, was_idle: bool
    ) -> str:
        if was_idle:
            msg = f"Now playing: **{started.title}**" if started else "Now playing"
            if count > 1:
                msg += f"\nand queued {count - 1} more track(s)"
            return msg
        if count == 1:
            return f"Queued: **{tracks[0].title}**"
        return f"Queued **{count}** tracks"

    async def cog_command_error(self, ctx: discord.ApplicationContext, error: Exception) -> None:
        error = getattr(error, "original", error)
        if isinstance(error, commands.NoPrivateMessage):
            msg = "This command only works in a server."
        else:
            log.exception("Command %s failed", getattr(ctx.command, "name", "?"), exc_info=error)
            msg = "Something went wrong."
        if ctx.response.is_done():
            await ctx.followup.send(msg, ephemeral=True)
        else:
            await ctx.respond(msg, ephemeral=True)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        user = self.bot.user
        if user is None or member.id != user.id or after.channel is not None:
            return
        gid = member.guild.id
        player = self.players.peek(gid)
        if player is None:
            return
        # Only clean up if the voice client is really gone; a newer player that is
        # connected (or still connecting) must be left alone.
        vc = player.voice_client
        if vc is not None and not vc.is_connected():
            await self.players.remove(gid)

    def cog_unload(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # no running loop; the runner shuts players down explicitly
        task = loop.create_task(self.players.shutdown())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @discord.slash_command(description="Play a song from YouTube, Spotify, or a search query")
    @discord.guild_only()
    async def play(self, ctx: discord.ApplicationContext, query: str) -> None:
        channel = self._voice_channel(ctx)
        if channel is None:
            await ctx.respond("You need to be in a voice channel.", ephemeral=True)
            return
        await ctx.defer()
        player = self._player(ctx)
        if not await self._ensure_connected(ctx, player, channel):
            return
        try:
            tracks = await resolve(query, spotify=self.spotify)
        except ResolveError as e:
            await ctx.followup.send(str(e))
            return
        if not tracks:
            await ctx.followup.send("No results found.")
            return
        was_idle = not player.current
        count = player.enqueue(tracks)
        if was_idle:
            await player.play_next()
            if player.current is None:
                await ctx.followup.send(
                    "Couldn't start playback. Check the bot's logs.", ephemeral=True
                )
                return
        await ctx.followup.send(
            self._play_message(player.current if was_idle else None, tracks, count, was_idle)
        )

    @discord.slash_command(description="Skip the current track")
    @discord.guild_only()
    async def skip(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)
        skipped = await player.skip()
        if skipped:
            await ctx.respond(f"Skipped: **{skipped.title}**")
        else:
            await ctx.respond("Nothing is playing.", ephemeral=True)

    @discord.slash_command(description="Stop playback and clear the queue")
    @discord.guild_only()
    async def stop(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)
        await self.players.remove(player.guild_id)
        await ctx.respond("Stopped and disconnected.")

    @discord.slash_command(description="Pause playback")
    @discord.guild_only()
    async def pause(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)
        if player.pause():
            await ctx.respond("Paused.")
        else:
            await ctx.respond("Nothing to pause.", ephemeral=True)

    @discord.slash_command(description="Resume playback")
    @discord.guild_only()
    async def resume(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)
        if player.resume():
            await ctx.respond("Resumed.")
        else:
            await ctx.respond("Nothing to resume.", ephemeral=True)

    @discord.slash_command(description="Show the current queue")
    @discord.guild_only()
    async def queue(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)

        if not player.current and not player.queue:
            await ctx.respond("Queue is empty.", ephemeral=True)
            return

        embed = discord.Embed(title="Music Queue", color=discord.Color.blurple())

        if player.current:
            embed.add_field(name="Now Playing", value=player.current.title, inline=False)

        if player.queue:
            upcoming = "\n".join(
                f"`{i + 1}.` {t.title}" for i, t in enumerate(list(player.queue)[:10])
            )
            remaining = len(player.queue) - 10
            if remaining > 0:
                upcoming += f"\n... and {remaining} more"
            embed.add_field(name="Up Next", value=upcoming, inline=False)

        await ctx.respond(embed=embed)

    @discord.slash_command(name="np", description="Show what's currently playing")
    @discord.guild_only()
    async def now_playing(self, ctx: discord.ApplicationContext) -> None:
        player = self._player(ctx)
        if player.current:
            embed = discord.Embed(
                title="Now Playing",
                description=player.current.title,
                color=discord.Color.green(),
            )
            await ctx.respond(embed=embed)
        else:
            await ctx.respond("Nothing is playing.", ephemeral=True)
