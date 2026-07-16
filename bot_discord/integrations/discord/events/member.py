import discord
from discord.ext import commands


class MemberEvents(commands.Cog):
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        channel = discord.utils.get(member.guild.text_channels, name="geral")
        if channel:
            await channel.send(f"Bem-vindo(a), {member.mention}!")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        channel = discord.utils.get(member.guild.text_channels, name="geral")
        if channel:
            await channel.send(f"{member.display_name} saiu do servidor.")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(MemberEvents())
