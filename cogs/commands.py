import json
import os
import discord
from discord.ext import commands
from utils.tmdb import search_movie, format_movie_embed_data, get_trending
from utils.time_parser import extract_time, format_timestamp
from config import DEFAULT_SKIP_SECONDS

WATCHLIST_PATH = "data/watchlist.json"


def load_watchlist() -> dict:
    if not os.path.exists(WATCHLIST_PATH):
        return {}
    with open(WATCHLIST_PATH, "r") as f:
        return json.load(f)


def save_watchlist(data: dict):
    os.makedirs("data", exist_ok=True)
    with open(WATCHLIST_PATH, "w") as f:
        json.dump(data, f, indent=2)


class CommandsCog(commands.Cog, name="Commands"):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _get_player(self, guild_id: int):
        cog = self.bot.get_cog("Player")
        return cog.get_player(guild_id) if cog else None

    # ------------------------------------------------------------------ #
    # Playback text commands (fallback if voice fails)                    #
    # ------------------------------------------------------------------ #

    @commands.command(name="play")
    async def play(self, ctx: commands.Context, *, query: str):
        """Search YouTube and play audio in VC. Usage: !play <title>"""
        if not ctx.author.voice:
            return await ctx.send("❌ Join a voice channel first.")

        # Connect if not already
        if not ctx.voice_client:
            vc = await ctx.author.voice.channel.connect()
        else:
            vc = ctx.voice_client

        player_cog = self.bot.get_cog("Player")
        player = player_cog.create_player(vc)

        msg = await ctx.send(f"🔍 Searching for **{query}**...")

        success = await player.load(query)
        if not success:
            await msg.edit(content="❌ Couldn't find that. Try a more specific title.")
            return

        player.play(start=0)
        await msg.edit(content=f"▶️ Now playing: **{player.title}**")

    @commands.command(name="pause")
    async def pause(self, ctx: commands.Context):
        """Pause playback."""
        player = self._get_player(ctx.guild.id)
        if player:
            player.pause()
            await ctx.send(f"⏸️ Paused at `{format_timestamp(player.current_position)}`")
        else:
            await ctx.send("❌ Nothing is playing.")

    @commands.command(name="resume")
    async def resume(self, ctx: commands.Context):
        """Resume playback."""
        player = self._get_player(ctx.guild.id)
        if player and player.is_paused:
            player.resume()
            await ctx.send("▶️ Resumed.")
        else:
            await ctx.send("❌ Nothing is paused.")

    @commands.command(name="skip")
    async def skip(self, ctx: commands.Context, seconds: int = DEFAULT_SKIP_SECONDS):
        """Skip forward N seconds. Usage: !skip 30"""
        player = self._get_player(ctx.guild.id)
        if player:
            player.skip_forward(seconds)
            await ctx.send(f"⏩ Skipped +{seconds}s → `{format_timestamp(player.current_position)}`")
        else:
            await ctx.send("❌ Nothing is playing.")

    @commands.command(name="back")
    async def back(self, ctx: commands.Context, seconds: int = DEFAULT_SKIP_SECONDS):
        """Go back N seconds. Usage: !back 30"""
        player = self._get_player(ctx.guild.id)
        if player:
            player.skip_back(seconds)
            await ctx.send(f"⏪ Rewound -{seconds}s → `{format_timestamp(player.current_position)}`")
        else:
            await ctx.send("❌ Nothing is playing.")

    @commands.command(name="seek")
    async def seek(self, ctx: commands.Context, *, timestamp: str):
        """
        Jump to a timestamp. Usage: !seek 1:20:00  or  !seek 80
        """
        player = self._get_player(ctx.guild.id)
        if not player:
            return await ctx.send("❌ Nothing is playing.")

        # Try HH:MM:SS or MM:SS format first
        parts = timestamp.strip().split(":")
        try:
            if len(parts) == 3:
                seconds = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
            elif len(parts) == 2:
                seconds = int(parts[0]) * 60 + int(parts[1])
            else:
                seconds = int(parts[0])
        except ValueError:
            seconds = extract_time(timestamp)

        if seconds is None:
            return await ctx.send("❌ Couldn't parse that timestamp.")

        player.seek_to(seconds)
        await ctx.send(f"⏭️ Jumped to `{format_timestamp(seconds)}`")

    @commands.command(name="stop")
    async def stop(self, ctx: commands.Context):
        """Stop playback."""
        player_cog = self.bot.get_cog("Player")
        player = self._get_player(ctx.guild.id)
        if player:
            player.stop()
            player_cog.remove_player(ctx.guild.id)
            await ctx.send("⏹️ Stopped.")
        else:
            await ctx.send("❌ Nothing is playing.")

    @commands.command(name="now")
    async def now(self, ctx: commands.Context):
        """Show current playback position."""
        player = self._get_player(ctx.guild.id)
        if player:
            await ctx.send(player.status_line)
        else:
            await ctx.send("❌ Nothing is playing.")

    # ------------------------------------------------------------------ #
    # Movie info / search                                                  #
    # ------------------------------------------------------------------ #

    @commands.command(name="search")
    async def search(self, ctx: commands.Context, *, query: str):
        """Search TMDB for a movie. Usage: !search Interstellar"""
        results = search_movie(query)
        if not results:
            return await ctx.send("❌ No results found.")

        embed = discord.Embed(
            title=f"🔍 Results for \"{query}\"",
            color=discord.Color.dark_blue()
        )
        for i, movie in enumerate(results[:5], 1):
            data = format_movie_embed_data(movie)
            embed.add_field(
                name=f"{i}. {data['title']} ({data['year']})",
                value=f"⭐ {data['rating']:.1f}/10 — {data['overview'][:100]}...",
                inline=False
            )
        await ctx.send(embed=embed)

    @commands.command(name="info")
    async def info(self, ctx: commands.Context, *, title: str):
        """Get full movie info. Usage: !info The Dark Knight"""
        results = search_movie(title)
        if not results:
            return await ctx.send("❌ Movie not found.")

        data = format_movie_embed_data(results[0])
        embed = discord.Embed(
            title=f"🎬 {data['title']} ({data['year']})",
            description=data["overview"],
            color=discord.Color.dark_gold()
        )
        embed.add_field(name="Rating", value=f"⭐ {data['rating']:.1f}/10")
        if data["poster"]:
            embed.set_thumbnail(url=data["poster"])
        await ctx.send(embed=embed)

    @commands.command(name="trending")
    async def trending(self, ctx: commands.Context):
        """Show trending movies this week."""
        movies = get_trending()
        embed = discord.Embed(title="🔥 Trending Movies This Week", color=discord.Color.red())
        for i, movie in enumerate(movies, 1):
            data = format_movie_embed_data(movie)
            embed.add_field(
                name=f"{i}. {data['title']} ({data['year']})",
                value=f"⭐ {data['rating']:.1f}/10",
                inline=False
            )
        await ctx.send(embed=embed)

    # ------------------------------------------------------------------ #
    # Watchlist                                                            #
    # ------------------------------------------------------------------ #

    @commands.group(name="list", invoke_without_command=True)
    async def watchlist(self, ctx: commands.Context):
        """Show the server watchlist."""
        data = load_watchlist()
        guild_list = data.get(str(ctx.guild.id), [])
        if not guild_list:
            return await ctx.send("📋 Watchlist is empty. Add movies with `!list add <title>`")

        embed = discord.Embed(title="📋 Server Watchlist", color=discord.Color.blurple())
        for i, item in enumerate(guild_list, 1):
            embed.add_field(name=f"{i}. {item['title']} ({item['year']})", value="\u200b", inline=False)
        await ctx.send(embed=embed)

    @watchlist.command(name="add")
    async def list_add(self, ctx: commands.Context, *, title: str):
        """Add a movie to the watchlist. Usage: !list add Dune"""
        results = search_movie(title)
        if not results:
            return await ctx.send("❌ Couldn't find that movie on TMDB.")

        data = format_movie_embed_data(results[0])
        watchlist = load_watchlist()
        gid = str(ctx.guild.id)
        if gid not in watchlist:
            watchlist[gid] = []

        # Prevent duplicates
        if any(m["id"] == data["id"] for m in watchlist[gid]):
            return await ctx.send(f"⚠️ **{data['title']}** is already in the list.")

        watchlist[gid].append(data)
        save_watchlist(watchlist)
        await ctx.send(f"✅ Added **{data['title']} ({data['year']})** to the watchlist.")

    @watchlist.command(name="remove")
    async def list_remove(self, ctx: commands.Context, index: int):
        """Remove a movie by number. Usage: !list remove 2"""
        watchlist = load_watchlist()
        gid = str(ctx.guild.id)
        guild_list = watchlist.get(gid, [])

        if index < 1 or index > len(guild_list):
            return await ctx.send("❌ Invalid number.")

        removed = guild_list.pop(index - 1)
        watchlist[gid] = guild_list
        save_watchlist(watchlist)
        await ctx.send(f"🗑️ Removed **{removed['title']}** from the list.")

    @watchlist.command(name="clear")
    async def list_clear(self, ctx: commands.Context):
        """Clear the entire watchlist."""
        watchlist = load_watchlist()
        watchlist[str(ctx.guild.id)] = []
        save_watchlist(watchlist)
        await ctx.send("🗑️ Watchlist cleared.")

    # ------------------------------------------------------------------ #
    # Help                                                                 #
    # ------------------------------------------------------------------ #

    @commands.command(name="movie")
    async def movie_help(self, ctx: commands.Context):
        """Show all commands."""
        embed = discord.Embed(
            title="🎬 Movie Bot Commands",
            color=discord.Color.dark_teal()
        )
        embed.add_field(name="Voice Commands (say in VC)", value=(
            "`pause` / `resume` / `stop`\n"
            "`skip [N seconds]` / `go back [N seconds]`\n"
            "`jump to [timestamp]`\n"
            "`where are we` — current position\n"
            "`play <title>` — search & play"
        ), inline=False)
        embed.add_field(name="Text Commands", value=(
            "`!play <title>` — search & play\n"
            "`!pause` / `!resume` / `!stop`\n"
            "`!skip [secs]` / `!back [secs]`\n"
            "`!seek 1:20:30` — jump to timestamp\n"
            "`!now` — show position"
        ), inline=False)
        embed.add_field(name="Movie Info", value=(
            "`!search <title>` — search TMDB\n"
            "`!info <title>` — full movie details\n"
            "`!trending` — trending this week"
        ), inline=False)
        embed.add_field(name="Watchlist", value=(
            "`!list` — show list\n"
            "`!list add <title>`\n"
            "`!list remove <number>`\n"
            "`!list clear`"
        ), inline=False)
        embed.add_field(name="Voice", value=(
            "`!join` — join your VC\n"
            "`!leave` — disconnect"
        ), inline=False)
        await ctx.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(CommandsCog(bot))
