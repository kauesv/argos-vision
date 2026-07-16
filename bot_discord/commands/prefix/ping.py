from discord.ext import commands

@commands.command(
    name="ping",
    description="Mostra a latencia do bot",
)
async def ping(ctx: commands.Context) -> None:
    latency = round(ctx.bot.latency * 1000)
    await ctx.send(f"Pong! Latencia: {latency}ms")


async def setup(bot: commands.Bot) -> None:
    bot.add_command(ping)
