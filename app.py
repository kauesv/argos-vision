import asyncio
from pathlib import Path

from config import get_settings
from database.connection import Database
from bot_discord.bot import ArgosVisionBot
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


async def main() -> None:
    """Initialize infrastructure and start the Discord bot."""

    settings = get_settings()

    database = Database(settings.sqlite_path)
    schema_sql = Path("database/schemas/tables.sql").read_text(encoding="utf-8")
    await database.initialize(schema_sql)

    ai_analysis_repository = AiAnalysisRepository(database)

    bot = ArgosVisionBot(ai_analysis_repository)
    async with bot:
        await bot.start(settings.discord_token)


if __name__ == "__main__":
    asyncio.run(main())
