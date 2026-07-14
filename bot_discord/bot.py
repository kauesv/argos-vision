import discord
from discord.ext import commands

from infrastructure.queue.service import QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


class ArgosVisionBot(commands.Bot):
    """Bot do Discord"""

    def __init__(
        self,
        ai_analysis_repository: AiAnalysisRepository,
        queue_service: QueueService,
    ) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = True
        intents.members = True
        intents.reactions = True

        super().__init__(command_prefix="av!", intents=intents)
        self.queue_service = queue_service

        self.ai_analysis_repositories = ai_analysis_repository

    async def setup_hook(self) -> None:
        from bot_discord.commands.registry import CommandRegistry
        from bot_discord.events.registry import register_all as register_events
        from bot_discord.tasks.registry import register_all as register_tasks

        for command in CommandRegistry.tree(self.ai_analysis_repositories):
            self.tree.add_command(command)

        for command in CommandRegistry.prefix():
            self.add_command(command)

        register_events(self)
        register_tasks(self)
        await self.tree.sync()
