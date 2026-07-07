from discord.ext import commands

from . import client, guild, member, message, reaction


def register_all(bot: commands.Bot) -> None:
    """Register all Discord event listeners for the bot instance."""

    client.register(bot)
    guild.register(bot)
    member.register(bot)
    message.register(bot)
    reaction.register(bot)
