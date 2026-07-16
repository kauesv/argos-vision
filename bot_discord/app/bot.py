import discord
from discord.ext import commands

from bot_discord.app.dependencies import BotDependencies


class ArgosVisionBot(commands.Bot):
    """Bot do Discord"""

    def __init__(self, dependencies: BotDependencies) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = True
        intents.members = True
        intents.reactions = True

        super().__init__(command_prefix="av!", intents=intents)

        self.dependencies = dependencies

    async def setup_hook(self) -> None:
        from bot_discord.app.bootstrap import sync_commands
        from bot_discord.app.extensions import EXTENSIONS

        for extension in EXTENSIONS:
            await self.load_extension(extension)
        await sync_commands(self)
