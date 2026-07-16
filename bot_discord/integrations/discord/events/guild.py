import logging

import discord
from discord.ext import commands, tasks

from bot_discord.integrations.discord.sync.guild_sync import sync_all_guilds, sync_guild
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


class GuildSyncEvents(commands.Cog):
    def __init__(
        self,
        bot: commands.Bot,
        repository: AiAnalysisRepository,
    ) -> None:
        self.bot = bot
        self.repository = repository
        self._startup_sync_done = False
        self.daily_guild_sync.start()

    def cog_unload(self) -> None:
        self.daily_guild_sync.cancel()

    @commands.Cog.listener("on_ready")
    async def on_ready_sync(self) -> None:
        if not self._startup_sync_done:
            await sync_all_guilds(
                self.repository,
                list(self.bot.guilds),
                reason="startup",
            )
            self._startup_sync_done = True

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        logging.info("Bot entrou no servidor: %s | ID: %s", guild.name, guild.id)
        await sync_guild(
            self.repository,
            guild,
            reason="guild_join",
        )

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        logging.info("Bot saiu do servidor: %s | ID: %s", guild.name, guild.id)
        await self.repository.guilds.soft_delete_guild(guild.id)

    @tasks.loop(hours=24)
    async def daily_guild_sync(self) -> None:
        await sync_all_guilds(
            self.repository,
            list(self.bot.guilds),
            reason="daily_refresh",
        )

    @daily_guild_sync.before_loop
    async def before_daily_guild_sync(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(GuildSyncEvents(bot, bot.dependencies.repository))
