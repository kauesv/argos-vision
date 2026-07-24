import asyncio
from pathlib import Path

from bot_discord.app.bot import ArgosVisionBot
from bot_discord.app.dependencies import BotDependencies
from config import get_settings
from database.connection import Database
from infrastructure.queue.factory import build_queue_service
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.langsmith_usage import LangSmithUsageService


async def main() -> None:
    """Initialize infrastructure and start the Discord bot."""

    settings = get_settings()

    # Banco de dados
    async with Database(settings.database_url) as database:
        schema_sql = Path("database/schemas/tables.sql").read_text(encoding="utf-8")
        await database.initialize(schema_sql)
        ai_analysis_repository = AiAnalysisRepository.build(database)

        # Fila
        queue_service = build_queue_service(settings)

        # Bot
        bot = ArgosVisionBot(
            BotDependencies(
                repository=ai_analysis_repository,
                queue_service=queue_service,
                usage_service=LangSmithUsageService(settings),
            )
        )
        async with bot:
            await bot.start(settings.discord_token)


if __name__ == "__main__":
    asyncio.run(main())
