from discord import app_commands
from discord.ext import commands

from bot_discord.commands.groups.ai_analysis import AiAnalysisAdminGroup
from bot_discord.commands.groups.ai_usage import AIUsageAdminGroup
from bot_discord.commands.groups.queue import QueueAdminGroup
from bot_discord.commands.prefix.ping import ping as prefix_ping
from bot_discord.commands.slash.ping import ping
from bot_discord.commands.slash.settings import build_settings_command
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


class CommandRegistry:

    @staticmethod
    def tree(
        ai_analysis_repository: AiAnalysisRepository,
    ) -> list[app_commands.Command | app_commands.Group]:
        return [
            ping,
            build_settings_command(ai_analysis_repository),
            AiAnalysisAdminGroup(ai_analysis_repository),
            AIUsageAdminGroup(ai_analysis_repository),
            QueueAdminGroup(ai_analysis_repository),
        ]

    @staticmethod
    def prefix() -> list[commands.Command]:
        return [
            prefix_ping,
        ]
