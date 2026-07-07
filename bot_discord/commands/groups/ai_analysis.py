from __future__ import annotations

from datetime import UTC, datetime

import discord
from discord import app_commands

from domain.choices import (
    RULE_TYPE_CHOICES,
    ACTION_CHOICES,
    LOG_TYPE_CHOICES,
    SEVERITY_CHOICES,
    AI_PROVIDER_CHOICES
)
from domain.models import (
    AIAnalysisChannelConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisPlatformConfig,
    AIAnalysisRuleConfig,
    Guild,
)
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class AiAnalysisAdminGroup(app_commands.Group):
    """Comandos administrativos para a configuração da análise por IA."""

    def __init__(self, repository: AiAnalysisRepository) -> None:
        super().__init__(name="ai_analysis", description="Configure AI analysis for this server")
        self.repository = repository

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild_id is None or permissions is None or not permissions.administrator:
            await interaction.response.send_message(
                "Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    async def _defer_ephemeral(self, interaction: discord.Interaction) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

    async def _ensure_guild(self, interaction: discord.Interaction) -> Guild:
        if interaction.guild is None or interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")

        return await self.repository.upsert_guild(
            Guild(
                id=interaction.guild_id,
                name=interaction.guild.name,
                owner_id=interaction.guild.owner_id,
                url_logo=str(interaction.guild.icon.url) if interaction.guild.icon else None,
                count_member=interaction.guild.member_count,
                preferred_locale=str(interaction.guild.preferred_locale),
                date_time_created=interaction.guild.created_at,
                is_enabled=True,
            )
        )

    @app_commands.command(
        name="watch_channel",
        description="Ativar a análise por IA para um canal de texto",
    )
    async def watch_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        minutes: app_commands.Range[int, 1, 120] = 5,
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        config = await self.repository.upsert_channel_config(
            AIAnalysisChannelConfig(
                guild_id=interaction.guild_id,
                channel_id=channel.id,
                collection_minutes=minutes,
                last_message_at=datetime.now(UTC),
            )
        )

        await interaction.followup.send(
            f"AI analysis enabled for {channel.mention} every {config.collection_minutes} minute(s).",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_interval",
        description="Atualize o intervalo de coleta para um canal monitorado.",
    )
    async def set_interval(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        minutes: app_commands.Range[int, 1, 120],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        existing = await self.repository.get_channel_config(interaction.guild_id, channel.id)
        last_message_at = datetime.now(UTC)
        if existing and existing.last_message_at is not None:
            last_message_at = existing.last_message_at

        config = await self.repository.upsert_channel_config(
            AIAnalysisChannelConfig(
                id=existing.id if existing else None,
                guild_id=interaction.guild_id,
                channel_id=channel.id,
                collection_minutes=minutes,
                last_message_at=last_message_at,
            )
        )

        await interaction.followup.send(
            f"Intervalo de coleta para {channel.mention} atualizado para {config.collection_minutes} minuto(s).",
            ephemeral=True,
        )

    @app_commands.command(
        name="unwatch_channel",
        description="Desativar a análise por IA para um canal monitorado",
    )
    async def unwatch_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self.repository.soft_delete_channel_config(interaction.guild_id, channel.id)
        await interaction.followup.send(
            f"AI analysis disabled for {channel.mention}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_log_channel",
        description="Configure um canal para logs das análises da IA",
    )
    @app_commands.choices(log_type=LOG_TYPE_CHOICES)
    async def set_log_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        log_type: app_commands.Choice[str],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        config = await self.repository.upsert_log_channel_config(
            AIAnalysisLogChannelConfig(
                guild_id=interaction.guild_id,
                channel_id=channel.id,
                log_type=log_type.value,
            )
        )

        await interaction.followup.send(
            f"Canal de log {channel.mention} configurado para eventos `{config.log_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="list_log_channels",
        description="Lista os canais de log de análise de IA configurados neste servidor",
    )
    async def list_log_channels(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        configs = await self.repository.list_log_channel_configs(interaction.guild_id)
        if not configs:
            await interaction.followup.send(
                "Nenhum canal de log de análise de IA está configurado neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            f"{index}. <#{config.channel_id}> (`{config.log_type}`)"
            for index, config in enumerate(configs, start=1)
        ]
        await interaction.followup.send(
            "Canais de log configurados:\n" + "\n".join(lines),
            ephemeral=True,
        )

    @app_commands.command(
        name="remove_log_channel",
        description="Remove um canal específico da lista de logs de análise de IA",
    )
    @app_commands.choices(log_type=LOG_TYPE_CHOICES)
    async def remove_log_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        log_type: app_commands.Choice[str],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        config = await self.repository.get_log_channel_config(
            interaction.guild_id,
            channel.id,
            log_type.value,
        )
        if config is None:
            configs = await self.repository.list_log_channel_configs(interaction.guild_id)
            if not configs:
                message = "Nenhum canal de log de análise de IA está configurado neste servidor."
            else:
                configured_channels = ", ".join(
                    f"<#{item.channel_id}> (`{item.log_type}`)" for item in configs
                )
                message = (
                    f"{channel.mention} não está configurado como canal de log para `{log_type.value}`. "
                    f"Canais atuais: {configured_channels}."
                )
            await interaction.followup.send(message, ephemeral=True)
            return

        await self.repository.soft_delete_log_channel_config(
            config.guild_id,
            config.channel_id,
            config.log_type,
        )

        await interaction.followup.send(
            f"Canal de log {channel.mention} removido da configuração de análise de IA para `{config.log_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_platform",
        description="Configure a plataforma de IA utilizada para a análise.",
    )
    @app_commands.choices(organization=AI_PROVIDER_CHOICES)
    async def set_platform(
        self,
        interaction: discord.Interaction,
        organization: app_commands.Choice[str],
        model: app_commands.Range[str, 1, 120],
        api_key: app_commands.Range[str, 1, 300],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        config = await self.repository.upsert_platform_config(
            AIAnalysisPlatformConfig(
                guild_id=interaction.guild_id,
                organization=organization.value,
                model=model,
                api_key=api_key,
            )
        )

        await interaction.followup.send(
            f"Platform `{config.organization}` configured with model `{config.model}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="add_rule",
        description="Criar uma regra de análise por IA",
    )
    @app_commands.choices(
        rule_type=RULE_TYPE_CHOICES,
        action_type=ACTION_CHOICES,
        severity=SEVERITY_CHOICES,
    )
    async def add_rule(
        self,
        interaction: discord.Interaction,
        rule_type: app_commands.Choice[str],
        violation_description: app_commands.Range[str, 1, 1000],
        action_type: app_commands.Choice[str],
        severity: app_commands.Choice[str],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        rule = await self.repository.upsert_rule(
            AIAnalysisRuleConfig(
                guild_id=interaction.guild_id,
                rule_type=rule_type.value,
                violation_description=violation_description,
                action_type=action_type.value,
                severity=severity.value,
            )
        )

        await interaction.followup.send(
            f"Rule `{rule.rule_type}` saved with action `{rule.action_type}` and severity `{rule.severity}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="status",
        description="Exibir a configuração atual de análise por IA para este servidor",
    )
    async def status(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)

        guild_id = interaction.guild_id
        guild = await self.repository.get_guild(guild_id)
        channel_configs = await self.repository.list_channel_configs(guild_id)
        log_configs = await self.repository.list_log_channel_configs(guild_id)
        platform_configs = await self.repository.list_platform_configs(guild_id)
        rules = await self.repository.list_rules(guild_id)

        lines = [
            f"guild: {guild.name if guild else guild_id}",
            f"watched_channels: {len(channel_configs)}",
            f"log_channels: {len(log_configs)}",
            f"platforms: {len(platform_configs)}",
            f"rules: {len(rules)}",
        ]

        if channel_configs:
            lines.append(
                "channels: "
                + ", ".join(
                    f"{config.channel_id} ({config.collection_minutes}m)"
                    for config in channel_configs[:5]
                )
            )

        if log_configs:
            lines.append(
                "logs: "
                + ", ".join(
                    f"{config.channel_id} ({config.log_type})"
                    for config in log_configs[:5]
                )
            )

        if platform_configs:
            lines.append(
                "platforms_preview: "
                + ", ".join(
                    f"{config.organization}:{config.model}"
                    for config in platform_configs[:5]
                )
            )

        if rules:
            lines.append(
                "rules_preview: "
                + ", ".join(
                    f"{rule.id}:{rule.rule_type}/{rule.severity}"
                    for rule in rules[:5]
                )
            )

        await interaction.followup.send("\n".join(lines), ephemeral=True)
