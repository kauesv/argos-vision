from discord.ext import commands


async def sync_commands(bot: commands.Bot) -> None:
    await bot.tree.sync()
