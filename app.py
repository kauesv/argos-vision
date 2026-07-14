import asyncio
from pathlib import Path

from bot_discord.bot import ArgosVisionBot
from config import get_settings
from database.connection import Database
from infrastructure.queue.rq import build_queues
from infrastructure.queue.service import QueuePolicy, QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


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
                job_ttl=settings.rq_job_ttl,
            ),
        )

        # Bot
        bot = ArgosVisionBot(
            ai_analysis_repository,
            queue_service,
        )
        async with bot:
            await bot.start(settings.discord_token)


if __name__ == "__main__":
    asyncio.run(main())
