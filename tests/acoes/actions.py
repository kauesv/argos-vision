import datetime
import discord
from discord.ext import commands
from bot_discord.bot import ArgosVisionBot

bot = ArgosVisionBot.instance()
guild = bot.get_guild(...)

async def get_member(bot: commands.Bot, guild_id: int, user_id: int) -> discord.Member:
    guild = bot.get_guild(guild_id)

    if guild is None:
        raise RuntimeError("Guild não encontrada no cache do bot.")

    member = guild.get_member(user_id)

    if member is None:
        member = await guild.fetch_member(user_id)

    return member


async def kick_user(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
    reason: str | None = None,
) -> None:
    
    member = await get_member(bot, guild_id, user_id)
    await member.kick(reason=reason)


async def ban_user(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
    reason: str | None = None,
    delete_message_seconds: int = 0,
) -> None:
    guild = bot.get_guild(guild_id)

    if guild is None:
        raise RuntimeError("Guild não encontrada no cache do bot.")

    await guild.ban(
        discord.Object(id=user_id),
        reason=reason,
        delete_message_seconds=delete_message_seconds,
    )


async def timeout_user(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
    seconds: int,
    reason: str | None = None,
) -> None:
    member = await get_member(bot, guild_id, user_id)

    until = discord.utils.utcnow() + datetime.timedelta(seconds=seconds)
    await member.timeout(until, reason=reason)


async def add_role_to_user(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
    role_id: int,
    reason: str | None = None,
) -> None:
    guild = bot.get_guild(guild_id)

    if guild is None:
        raise RuntimeError("Guild não encontrada no cache do bot.")

    member = await get_member(bot, guild_id, user_id)

    role = guild.get_role(role_id)
    if role is None:
        raise ValueError("Cargo não encontrado.")

    await member.add_roles(role, reason=reason)