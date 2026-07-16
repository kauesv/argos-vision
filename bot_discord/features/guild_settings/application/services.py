from dataclasses import dataclass
from typing import Any

from domain.models import Guild
from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
    AIAnalysisSetupService,
)
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


@dataclass(frozen=True, slots=True)
class GuildServiceStatus:
    key: str
    display_name: str
    enabled_label: str
    readiness_label: str
    summary: str


@dataclass(frozen=True, slots=True)
class GuildSettingsSnapshot:
    guild_name: str
    guild_enabled: bool
    services: list[GuildServiceStatus]

    @property
    def active_services_count(self) -> int:
        return sum(service.enabled_label == "Ativo" for service in self.services)


class GuildSettingsService:
    def __init__(self, repository: AiAnalysisRepository) -> None:
        self.repository = repository
        self.ai_analysis_setup_service = AIAnalysisSetupService(repository)
        self.ai_analysis_configuration_service = AIAnalysisConfigurationService(repository)

    async def ensure_discord_guild(self, guild: Any) -> Guild:
        return await self.ai_analysis_configuration_service.ensure_discord_guild(guild)

    async def get_snapshot(self, guild_id: int) -> GuildSettingsSnapshot:
        guild = await self.repository.guilds.get_guild(guild_id)
        ai_analysis_status = await self.ai_analysis_setup_service.get_status(guild_id)

        services = [
            GuildServiceStatus(
                key="ai_analysis",
                display_name="AI Analysis",
                enabled_label="Ativo" if ai_analysis_status.ai_analysis_enabled else "Desativado",
                readiness_label="Pronto" if ai_analysis_status.is_ready else "Pendente",
                summary=(
                    f"Setup {ai_analysis_status.progress_label} | "
                    f"canais={ai_analysis_status.watched_channels_count} | "
                    f"plataformas_ativas={ai_analysis_status.enabled_platforms_count} | "
                    f"regras={ai_analysis_status.rules_count}"
                ),
            ),
        ]

        return GuildSettingsSnapshot(
            guild_name=guild.name if guild is not None else str(guild_id),
            guild_enabled=guild.is_enabled if guild is not None else False,
            services=services,
        )

    async def set_guild_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> GuildSettingsSnapshot:
        updated = await self.repository.guilds.set_guild_enabled(guild_id, is_enabled=is_enabled)
        if updated is None:
            raise LookupError(f"Guild {guild_id} nao encontrada para atualizar estado global.")
        return await self.get_snapshot(guild_id)
