import logging

import discord
from discord.ext import commands, tasks

from bot_discord.services.guild_sync import sync_all_guilds, sync_guild


async def on_ready_sync() -> None:
    bot = on_ready_sync.__bot  # type: ignore[attr-defined]
    if not getattr(bot, "_guild_sync_initialized", False):
        await sync_all_guilds(
            bot.ai_analysis_repositories,
            list(bot.guilds),
            reason="startup",
        )
        bot._guild_sync_initialized = True

    if not daily_guild_sync.is_running():
        daily_guild_sync.start()


async def on_guild_join(guild: discord.Guild) -> None:
    logging.info("Bot entrou no servidor: %s | ID: %s", guild.name, guild.id)
    await sync_guild(
        on_guild_join.__bot.ai_analysis_repositories,  # type: ignore[attr-defined]
        guild,
        reason="guild_join",
    )


async def on_guild_remove(guild: discord.Guild) -> None:
    logging.info("Bot saiu do servidor: %s | ID: %s", guild.name, guild.id)
    await on_guild_remove.__bot.ai_analysis_repositories.guilds.soft_delete_guild(guild.id)  # type: ignore[attr-defined]


@tasks.loop(hours=24)
async def daily_guild_sync() -> None:
    bot = daily_guild_sync.__bot  # type: ignore[attr-defined]
    await sync_all_guilds(
        bot.ai_analysis_repositories,
        list(bot.guilds),
        reason="daily_refresh",
    )


@daily_guild_sync.before_loop
async def before_daily_guild_sync() -> None:
    await daily_guild_sync.__bot.wait_until_ready()  # type: ignore[attr-defined]


def register(bot: commands.Bot) -> None:
    on_ready_sync.__bot = bot  # type: ignore[attr-defined]
    on_guild_join.__bot = bot  # type: ignore[attr-defined]
    on_guild_remove.__bot = bot  # type: ignore[attr-defined]
    daily_guild_sync.__bot = bot  # type: ignore[attr-defined]
    bot.add_listener(on_ready_sync, "on_ready")
    bot.add_listener(on_guild_join)
    bot.add_listener(on_guild_remove)
