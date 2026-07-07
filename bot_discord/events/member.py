import discord
from discord.ext import commands


async def on_member_join(member: discord.Member) -> None:
    channel = discord.utils.get(member.guild.text_channels, name="geral")
    if channel:
        await channel.send(f"Bem-vindo(a), {member.mention}!")


async def on_member_remove(member: discord.Member) -> None:
    channel = discord.utils.get(member.guild.text_channels, name="geral")
    if channel:
        await channel.send(f"{member.display_name} saiu do servidor.")


def register(bot: commands.Bot) -> None:
    bot.add_listener(on_member_join)
    bot.add_listener(on_member_remove)
