import logging

import discord
from discord.ext import commands


class ReactionEvents(commands.Cog):
    @commands.Cog.listener()
    async def on_reaction_add(
        self,
        reaction: discord.Reaction,
        user: discord.User | discord.Member,
    ) -> None:
        if user.bot:
            return

        if str(reaction.emoji) == "✅":
            await reaction.message.channel.send(
                f"{user.mention} reagiu com ✅ na mensagem."
            )

    @commands.Cog.listener()
    async def on_reaction_remove(
        self,
        reaction: discord.Reaction,
        user: discord.User | discord.Member,
    ) -> None:
        if user.bot:
            return

        logging.info("%s removeu reacao %s", user, reaction.emoji)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ReactionEvents())
