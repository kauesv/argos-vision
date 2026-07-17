from datetime import UTC, datetime
from typing import Any

from bot_discord.features.ai_analysis.application.dto import (
    AIAnalysisSettingsSnapshot,
    AIAnalysisSetupStatus,
    SetupMutationGuard,
)
from domain.models import (
    AIAnalysisChannelConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisPlatformConfig,
    AIAnalysisRuleConfig,
    Guild,
)
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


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


def _truncate_list(values: list[str], *, limit: int = 5) -> list[str]:
    if len(values) <= limit:
        return values
    remaining = len(values) - limit
    return [*values[:limit], f"... e mais {remaining} item(ns)"]


class AIAnalysisConfigurationService:
    def __init__(self, repository: AiAnalysisRepository) -> None:
        self.repository = repository
        self.setup_service = AIAnalysisSetupService(repository)

    async def ensure_discord_guild(self, guild: Any) -> Guild:
        from bot_discord.integrations.discord.sync.guild_sync import ensure_guild_exists

        return await ensure_guild_exists(self.repository, guild)

    async def get_setup_progress_message(self, guild_id: int) -> str:
        status = await self.setup_service.get_status(guild_id)
        if not status.guild_enabled:
            return "Guild inativa no sistema. O servico de analise por IA nao sera executado."
        if not status.ai_analysis_enabled:
            return (
                f"Servico de analise por IA desativado neste servidor. "
                f"Setup configurado: {status.completed_required_steps}/{status.total_required_steps}."
            )
        if status.is_ready:
            return (
                f"Setup obrigatorio concluido ({status.progress_label}). "
                "A guild esta pronta para processar analises."
            )

        pending = "; ".join(status.missing_steps)
        return f"Setup obrigatorio: {status.progress_label}. Pendencias: {pending}."

    async def get_setup_status(self, guild_id: int) -> AIAnalysisSetupStatus:
        return await self.setup_service.get_status(guild_id)

    async def set_service_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisSetupStatus:
        return await self.setup_service.set_service_enabled(guild_id, is_enabled=is_enabled)

    async def list_channel_configs(self, guild_id: int) -> list[AIAnalysisChannelConfig]:
        return await self.repository.channels.list_channel_configs(guild_id)

    async def get_channel_config(
        self,
        guild_id: int,
        channel_id: int,
    ) -> AIAnalysisChannelConfig | None:
        return await self.repository.channels.get_channel_config(guild_id, channel_id)

    async def upsert_channel_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        collection_minutes: int,
        config_id: int | None = None,
        last_message_at: datetime | None = None,
    ) -> AIAnalysisChannelConfig:
        return await self.repository.channels.upsert_channel_config(
            AIAnalysisChannelConfig(
                id=config_id,
                guild_id=guild_id,
                channel_id=channel_id,
                collection_minutes=collection_minutes,
                last_message_at=last_message_at or datetime.now(UTC),
            )
        )

    async def set_channel_interval(
        self,
        *,
        guild_id: int,
        channel_id: int,
        collection_minutes: int,
    ) -> AIAnalysisChannelConfig:
        existing = await self.get_channel_config(guild_id, channel_id)
        last_message_at = datetime.now(UTC)
        if existing and existing.last_message_at is not None:
            last_message_at = existing.last_message_at

        return await self.upsert_channel_config(
            guild_id=guild_id,
            channel_id=channel_id,
            collection_minutes=collection_minutes,
            config_id=existing.id if existing else None,
            last_message_at=last_message_at,
        )

    async def remove_channel_config(
        self,
        guild_id: int,
        channel_id: int,
    ) -> None:
        await self.repository.channels.soft_delete_channel_config(guild_id, channel_id)

    async def remove_channel_config_checked(
        self,
        guild_id: int,
        channel_id: int,
    ) -> SetupMutationGuard:
        guard = await self.setup_service.can_remove_channel(guild_id, channel_id)
        if not guard.allowed:
            return guard
        await self.remove_channel_config(guild_id, channel_id)
        return SetupMutationGuard(allowed=True)

    async def list_log_channel_configs(self, guild_id: int) -> list[AIAnalysisLogChannelConfig]:
        return await self.repository.audits.list_log_channel_configs(guild_id)

    async def get_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> AIAnalysisLogChannelConfig | None:
        return await self.repository.audits.get_log_channel_config(guild_id, channel_id, log_type)

    async def upsert_log_channel_config(
        self,
        *,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> AIAnalysisLogChannelConfig:
        return await self.repository.audits.upsert_log_channel_config(
            AIAnalysisLogChannelConfig(
                guild_id=guild_id,
                channel_id=channel_id,
                log_type=log_type,
            )
        )

    async def remove_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> None:
        await self.repository.audits.soft_delete_log_channel_config(guild_id, channel_id, log_type)

    async def list_platform_configs(self, guild_id: int) -> list[AIAnalysisPlatformConfig]:
        return await self.repository.platforms.list_platform_configs(guild_id)

    async def get_platform_config(
        self,
        guild_id: int,
        organization: str,
    ) -> AIAnalysisPlatformConfig | None:
        return await self.repository.platforms.get_platform_config(guild_id, organization)

    async def get_platform_config_by_id(
        self,
        guild_id: int,
        platform_id: int,
    ) -> AIAnalysisPlatformConfig | None:
        return await self.repository.platforms.get_platform_config_by_id(guild_id, platform_id)

    async def upsert_platform_config(
        self,
        *,
        guild_id: int,
        organization: str,
        model: str,
        api_key: str,
        is_enabled: bool = True,
        config_id: int | None = None,
    ) -> AIAnalysisPlatformConfig:
        return await self.repository.platforms.upsert_platform_config(
            AIAnalysisPlatformConfig(
                id=config_id,
                guild_id=guild_id,
                organization=organization,
                model=model,
                api_key=api_key,
                is_enabled=is_enabled,
            )
        )

    async def set_platform_enabled_by_id(
        self,
        guild_id: int,
        platform_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisPlatformConfig | None:
        return await self.repository.platforms.set_platform_enabled_by_id(
            guild_id,
            platform_id,
            is_enabled=is_enabled,
        )

    async def set_platform_enabled_checked(
        self,
        guild_id: int,
        platform_id: int,
        *,
        is_enabled: bool,
    ) -> tuple[SetupMutationGuard, AIAnalysisPlatformConfig | None]:
        if not is_enabled:
            guard = await self.setup_service.can_disable_platform(guild_id, platform_id)
            if not guard.allowed:
                return guard, None

        updated = await self.set_platform_enabled_by_id(
            guild_id,
            platform_id,
            is_enabled=is_enabled,
        )
        return SetupMutationGuard(allowed=True), updated

    async def list_rules(self, guild_id: int) -> list[AIAnalysisRuleConfig]:
        return await self.repository.rules.list_rules(guild_id)

    async def get_rule(self, rule_id: int) -> AIAnalysisRuleConfig | None:
        return await self.repository.rules.get_rule(rule_id)

    async def upsert_rule(
        self,
        *,
        guild_id: int,
        rule_type: str,
        violation_description: str,
        action_type: str,
        severity: str,
        rule_id: int | None = None,
    ) -> AIAnalysisRuleConfig:
        return await self.repository.rules.upsert_rule(
            AIAnalysisRuleConfig(
                id=rule_id,
                guild_id=guild_id,
                rule_type=rule_type,
                violation_description=violation_description,
                action_type=action_type,
                severity=severity,
            )
        )

    async def remove_rule(self, rule_id: int) -> None:
        await self.repository.rules.soft_delete_rule(rule_id)

    async def remove_rule_checked(
        self,
        guild_id: int,
        rule_id: int,
    ) -> SetupMutationGuard:
        guard = await self.setup_service.can_remove_rule(guild_id, rule_id)
        if not guard.allowed:
            return guard
        await self.remove_rule(rule_id)
        return SetupMutationGuard(allowed=True)

    async def get_settings_snapshot(self, guild_id: int) -> AIAnalysisSettingsSnapshot:
        guild = await self.repository.guilds.get_guild(guild_id)
        channel_configs = await self.list_channel_configs(guild_id)
        log_configs = await self.list_log_channel_configs(guild_id)
        platform_configs = await self.list_platform_configs(guild_id)
        rules = await self.list_rules(guild_id)
        setup_status = await self.get_setup_status(guild_id)

        watched_channels = _truncate_list(
            [
                f"<#{config.channel_id}> ({config.collection_minutes}m)"
                for config in channel_configs
            ]
        )
        log_channels = _truncate_list(
            [f"<#{config.channel_id}> ({config.log_type})" for config in log_configs]
        )
        platforms = _truncate_list(
            [
                f"`{config.id}` {config.organization}/{config.model}"
                f"{' [ativa]' if config.is_enabled else ''}"
                for config in platform_configs
            ]
        )
        rules_preview = _truncate_list(
            [
                f"`{rule.id}` {rule.rule_type}/{rule.action_type}/{rule.severity}"
                for rule in rules
            ]
        )

        next_steps = setup_status.missing_steps or ["Nenhuma pendencia obrigatoria."]
        checklist_lines = [
            f"[{'x' if setup_status.has_watched_channel else ' '}] Canal monitorado",
            f"[{'x' if setup_status.has_enabled_platform else ' '}] Plataforma ativa",
            f"[{'x' if setup_status.has_rules else ' '}] Regra cadastrada",
        ]

        return AIAnalysisSettingsSnapshot(
            guild_name=guild.name if guild else str(guild_id),
            guild_status_label="Ativa" if setup_status.guild_enabled else "Inativa",
            service_status_label="Ativo" if setup_status.ai_analysis_enabled else "Desativado",
            checklist_lines=checklist_lines,
            watched_channels=watched_channels,
            log_channels=log_channels,
            platforms=platforms,
            rules=rules_preview,
            setup_summary=(
                f"Obrigatorio concluido: {setup_status.progress_label} | "
                f"canais={setup_status.watched_channels_count} | "
                f"plataformas={setup_status.platforms_count} "
                f"(ativas={setup_status.enabled_platforms_count}) | "
                f"regras={setup_status.rules_count}"
            ),
            status_label="Pronto" if setup_status.is_ready else "Pendente",
            progress_label=setup_status.progress_label,
            next_steps=next_steps,
        )
