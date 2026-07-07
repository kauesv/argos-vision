from discord.ext import commands

@commands.command(
    name="ping",
    description="Mostra a latência do bot"
)
async def ping(ctx: commands.Context):
    latency = round(ctx.bot.latency * 1000)
    await ctx.send(f"🏓 Pong! Latência: {latency}ms")