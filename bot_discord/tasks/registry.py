from discord.ext import commands

from . import ai_analysis_collection


def register_all(bot: commands.Bot) -> None:
    """Register all background tasks for the bot instance."""

    ai_analysis_collection.register(bot)
