import asyncio
from pathlib import Path

from bot_discord.app.bot import ArgosVisionBot
from bot_discord.app.dependencies import BotDependencies
from config import get_settings
from database.connection import Database
from infrastructure.queue.rq import build_queues
from infrastructure.queue.service import QueuePolicy, QueueService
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
        queues = build_queues(settings)
        queue_service = QueueService(
            queues,
            QueuePolicy(
                result_ttl=settings.rq_result_ttl,
                failure_ttl=settings.rq_failure_ttl,
                retry_max=settings.rq_retry_max,
                retry_interval_seconds=settings.rq_retry_interval_seconds,
                job_timeout=settings.rq_job_timeout,
                job_ttl=settings.rq_job_ttl,
            ),
        )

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
