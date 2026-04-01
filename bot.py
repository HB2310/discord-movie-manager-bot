import asyncio
import discord
from discord.ext import commands
from config import DISCORD_TOKEN


intents = discord.Intents.all()
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)


@bot.event
async def on_ready():
    print(f"[bot] Logged in as {bot.user} (ID: {bot.user.id})")
    print("[bot] Ready.")


@bot.event
async def on_command_error(ctx: commands.Context, error):
    if isinstance(error, commands.CommandNotFound):
        return  # ignore unknown commands silently
    if isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Missing argument: `{error.param.name}`")
    else:
        await ctx.send(f"❌ Error: {error}")
        raise error


async def main():
    async with bot:
        await bot.load_extension("cogs.player")
        await bot.load_extension("cogs.voice")
        await bot.load_extension("cogs.commands")
        await bot.start(DISCORD_TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
