from typing import Any

from domain.models import AIAnalysisPlatformConfig, Guild
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.langsmith_usage import (
    LangSmithUsageError,
    LangSmithUsageLimitError,
    LangSmithUsageService,
    UsageReport,
)

__all__ = [
    "AIUsageReportingService",
    "LangSmithUsageError",
    "LangSmithUsageLimitError",
    "UsageReport",
]


class AIUsageReportingService:
    def __init__(
        self,
        repository: AiAnalysisRepository,
        service: LangSmithUsageService,
    ) -> None:
        self._repository = repository
        self._service = service

    async def ensure_discord_guild(self, guild: Any) -> Guild:
        from bot_discord.integrations.discord.sync.guild_sync import ensure_guild_exists

        return await ensure_guild_exists(self._repository, guild)

    async def list_platform_configs(self, guild_id: int) -> list[AIAnalysisPlatformConfig]:
        return await self._repository.platforms.list_platform_configs(guild_id)

    def build_report(
        self,
        *,
        guild_id: int,
        period_type: str,
        value: int,
        year: int | None = None,
        channel_id: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        scope_label: str,
    ) -> UsageReport:
        return self._service.build_report(
            guild_id=guild_id,
            period_type=period_type,
            value=value,
            year=year,
            channel_id=channel_id,
            provider=provider,
            model=model,
            scope_label=scope_label,
        )
