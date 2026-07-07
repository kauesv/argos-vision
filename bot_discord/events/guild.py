import logging

import discord
from discord.ext import commands


async def on_guild_join(guild: discord.Guild) -> None:
    logging.info("Bot entrou no servidor: %s | ID: %s", guild.name, guild.id)


async def on_guild_remove(guild: discord.Guild) -> None:
    logging.info("Bot saiu do servidor: %s | ID: %s", guild.name, guild.id)


def register(bot: commands.Bot) -> None:
    bot.add_listener(on_guild_join)
    bot.add_listener(on_guild_remove)
