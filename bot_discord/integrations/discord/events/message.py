import logging

import discord
from discord.ext import commands


class MessageEvents(commands.Cog):
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        if "bom dia" in message.content.lower():
            await message.channel.send(f"Bom dia, {message.author.mention}!")

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot:
            return

        logging.info(
            "Mensagem apagada em #%s por %s: %s",
            message.channel,
            message.author,
            message.content,
        )

    @commands.Cog.listener()
    async def on_message_edit(
        self,
        before: discord.Message,
        after: discord.Message,
    ) -> None:
        if before.author.bot or before.content == after.content:
            return

        logging.info(
            "Mensagem editada por %s: '%s' -> '%s'",
            before.author,
            before.content,
            after.content,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MessageEvents())
