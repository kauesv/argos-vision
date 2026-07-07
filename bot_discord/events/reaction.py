import logging

import discord
from discord.ext import commands


async def on_reaction_add(reaction: discord.Reaction, user: discord.User | discord.Member) -> None:
    if user.bot:
        return

    if str(reaction.emoji) == "✅":
        await reaction.message.channel.send(f"{user.mention} reagiu com ✅ na mensagem.")


async def on_reaction_remove(
    reaction: discord.Reaction,
    user: discord.User | discord.Member,
) -> None:
    if user.bot:
        return

    logging.info("%s removeu reacao %s", user, reaction.emoji)


def register(bot: commands.Bot) -> None:
    bot.add_listener(on_reaction_add)
    bot.add_listener(on_reaction_remove)
