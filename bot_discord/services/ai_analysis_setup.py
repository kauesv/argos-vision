from dataclasses import dataclass

from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


@dataclass(frozen=True, slots=True)
class SetupMutationGuard:
    allowed: bool
    message: str | None = None


@dataclass(frozen=True, slots=True)
class AIAnalysisSetupStatus:
    guild_id: int
    guild_enabled: bool
    ai_analysis_enabled: bool
    watched_channels_count: int
    platforms_count: int
    enabled_platforms_count: int
    rules_count: int

    @property
    def has_watched_channel(self) -> bool:
        return self.watched_channels_count > 0

    @property
    def has_enabled_platform(self) -> bool:
        return self.enabled_platforms_count > 0

    @property
    def has_rules(self) -> bool:
        return self.rules_count > 0

    @property
    def completed_required_steps(self) -> int:
        return sum(
            (
                self.has_watched_channel,
                self.has_enabled_platform,
                self.has_rules,
            )
        )

    @property
    def total_required_steps(self) -> int:
        return 3

    @property
    def is_ready(self) -> bool:
        return (
            self.guild_enabled
            and self.ai_analysis_enabled
            and self.completed_required_steps == self.total_required_steps
        )

    @property
    def is_service_active(self) -> bool:
        return self.guild_enabled and self.ai_analysis_enabled

    @property
    def missing_steps(self) -> list[str]:
        steps: list[str] = []
        if not self.guild_enabled:
            steps.append("Guild desativada no sistema")
            return steps
        if not self.ai_analysis_enabled:
            steps.append("Ativar o servico de analise por IA")
            return steps
        if not self.has_watched_channel:
            steps.append("Definir ao menos um canal monitorado")
        if not self.has_enabled_platform:
            steps.append("Ativar uma plataforma de IA")
        if not self.has_rules:
            steps.append("Criar ao menos uma regra")
        return steps

    @property
    def progress_label(self) -> str:
        return f"{self.completed_required_steps}/{self.total_required_steps}"


class AIAnalysisSetupService:
    def __init__(self, repository: AiAnalysisRepository) -> None:
        self.repository = repository

    async def get_status(self, guild_id: int) -> AIAnalysisSetupStatus:
        guild = await self.repository.guilds.get_guild(guild_id)
        channel_configs = await self.repository.channels.list_channel_configs(guild_id)
        platform_configs = await self.repository.platforms.list_platform_configs(guild_id)
        enabled_platform = await self.repository.platforms.get_enabled_platform_config(guild_id)
        rules = await self.repository.rules.list_rules(guild_id)

        return AIAnalysisSetupStatus(
            guild_id=guild_id,
            guild_enabled=guild.is_enabled if guild is not None else False,
            ai_analysis_enabled=guild.ai_analysis_enabled if guild is not None else False,
            watched_channels_count=len(channel_configs),
            platforms_count=len(platform_configs),
            enabled_platforms_count=1 if enabled_platform is not None else 0,
            rules_count=len(rules),
        )

    async def is_ready(self, guild_id: int) -> bool:
        status = await self.get_status(guild_id)
        return status.is_ready

    async def set_service_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisSetupStatus:
        updated = await self.repository.guilds.set_ai_analysis_enabled(
            guild_id,
            is_enabled=is_enabled,
        )
        if updated is None:
            raise LookupError(f"Guild {guild_id} nao encontrada para atualizar ai_analysis_enabled.")
        return await self.get_status(guild_id)

    async def can_remove_channel(self, guild_id: int, channel_id: int) -> SetupMutationGuard:
        status = await self.get_status(guild_id)
        if not status.is_service_active:
            return SetupMutationGuard(allowed=True)

        channel_configs = await self.repository.channels.list_channel_configs(guild_id)
        if len(channel_configs) <= 1 and any(config.channel_id == channel_id for config in channel_configs):
            return SetupMutationGuard(
                allowed=False,
                message=(
                    "Nao e permitido remover o ultimo canal monitorado. "
                    "Adicione outro canal antes para nao interromper a analise ou desative o serviço no /ai_analysis settings"
                ),
            )
        return SetupMutationGuard(allowed=True)

    async def can_disable_platform(self, guild_id: int, platform_id: int) -> SetupMutationGuard:
        status = await self.get_status(guild_id)
        if not status.is_service_active:
            return SetupMutationGuard(allowed=True)

        enabled_platform = await self.repository.platforms.get_enabled_platform_config(guild_id)
        if enabled_platform is not None and enabled_platform.id == platform_id:
            platform_configs = await self.repository.platforms.list_platform_configs(guild_id)
            enabled_platforms = [config for config in platform_configs if config.is_enabled]
            if len(enabled_platforms) <= 1:
                return SetupMutationGuard(
                    allowed=False,
                    message=(
                        "Nao e permitido desativar a ultima plataforma ativa."
                        "Ative outra plataforma antes para nao interromper a analise ou desative o serviço no /ai_analysis settings"
                    ),
                )
        return SetupMutationGuard(allowed=True)

    async def can_remove_rule(self, guild_id: int, rule_id: int) -> SetupMutationGuard:
        status = await self.get_status(guild_id)
        if not status.is_service_active:
            return SetupMutationGuard(allowed=True)

        rules = await self.repository.rules.list_rules(guild_id)
        if len(rules) <= 1 and any(rule.id == rule_id for rule in rules):
            return SetupMutationGuard(
                allowed=False,
                message=(
                    "Nao e permitido remover a ultima regra configurada."
                    "Crie outra regra antes para manter a analise operacional ou desative o serviço no /ai_analysis settings."
                ),
            )
        return SetupMutationGuard(allowed=True)
