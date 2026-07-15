from datetime import UTC, datetime

import discord
from discord import app_commands

from bot_discord.views.pagination import PaginatedEmbedView, paginate_lines
from bot_discord.services.guild_sync import ensure_guild_exists
from domain.choices import (
    RULE_TYPE_CHOICES,
    ACTION_CHOICES,
    LOG_TYPE_CHOICES,
    SEVERITY_CHOICES,
    AI_PROVIDER_CHOICES,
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
    """Administrative commands for AI analysis settings."""

    def __init__(self, repository: AiAnalysisRepository) -> None:
        super().__init__(name="ai_analysis", description="Configure AI analysis for this server")
        self.repository = repository

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Filtro automático executado antes de cada comando do grupo.

            Ele verifica 3 coisas:
                - Se a interação veio de um servidor (interaction.guild_id).
                - Se o usuário tem guild_permissions.
                - Se ele é administrador (permissions.administrator).
        """
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild_id is None or permissions is None or not permissions.administrator:
            await interaction.response.send_message(
                "Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    async def _defer_ephemeral(self, interaction: discord.Interaction) -> None:
        """Defere a resposta da interação de forma efêmera, se ainda não foi respondida, que vai responder depois se demorar."""
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

    async def _ensure_guild(self, interaction: discord.Interaction) -> Guild:
        """Garante a existência da guild no banco como fallback defensivo."""
        if interaction.guild is None or interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")

        return await ensure_guild_exists(self.repository, interaction.guild)

    @app_commands.command(
        name="watch_channel",
        description="Ativar a analise por IA para um canal de texto",
    )
    async def watch_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        minutes: app_commands.Range[int, 1, 120] = 5,
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        config = await self.repository.channels.upsert_channel_config(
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

        existing = await self.repository.channels.get_channel_config(interaction.guild_id, channel.id)
        last_message_at = datetime.now(UTC)
        if existing and existing.last_message_at is not None:
            last_message_at = existing.last_message_at

        config = await self.repository.channels.upsert_channel_config(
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
        description="Desativar a analise por IA para um canal monitorado",
    )
    async def unwatch_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)
        await self.repository.channels.soft_delete_channel_config(interaction.guild_id, channel.id)
        await interaction.followup.send(
            f"AI analysis disabled for {channel.mention}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_log_channel",
        description="Configure um canal para logs das analises da IA",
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

        config = await self.repository.audits.upsert_log_channel_config(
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
        description="Lista os canais de log de analise de IA configurados neste servidor",
    )
    async def list_log_channels(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        configs = await self.repository.audits.list_log_channel_configs(interaction.guild_id)
        if not configs:
            await interaction.followup.send(
                "Nenhum canal de log de analise de IA esta configurado neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            f"{index} - <#{config.channel_id}> (`{config.log_type}`)"
            for index, config in enumerate(configs, start=1)
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Canais de log configurados",
                lines=lines,
                empty_message="Nenhum canal de log configurado.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="remove_log_channel",
        description="Remove um canal especifico da lista de logs de analise de IA",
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

        config = await self.repository.audits.get_log_channel_config(
            interaction.guild_id,
            channel.id,
            log_type.value,
        )
        if config is None:
            configs = await self.repository.audits.list_log_channel_configs(interaction.guild_id)
            if not configs:
                message = "Nenhum canal de log de analise de IA esta configurado neste servidor."
            else:
                configured_channels = ", ".join(
                    f"<#{item.channel_id}> (`{item.log_type}`)" for item in configs
                )
                message = (
                    f"{channel.mention} nao esta configurado como canal de log para `{log_type.value}`. "
                    f"Canais atuais: {configured_channels}."
                )
            await interaction.followup.send(message, ephemeral=True)
            return

        await self.repository.audits.soft_delete_log_channel_config(
            config.guild_id,
            config.channel_id,
            config.log_type,
        )

        await interaction.followup.send(
            f"Canal de log {channel.mention} removido da configuracao de analise de IA para `{config.log_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="set_platform",
        description="Configure a plataforma de IA utilizada para a analise.",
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

        config = await self.repository.platforms.upsert_platform_config(
            AIAnalysisPlatformConfig(
                guild_id=interaction.guild_id,
                organization=organization.value,
                model=model,
                api_key=api_key,
                is_enabled=True,
            )
        )

        await interaction.followup.send(
            f"Platform `{config.organization}` configured with model `{config.model}` and set as active.",
            ephemeral=True,
        )

    @app_commands.command(
        name="list_platforms",
        description="Lista as plataformas de IA configuradas neste servidor",
    )
    async def list_platforms(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        platform_configs = await self.repository.platforms.list_platform_configs(interaction.guild_id)
        if not platform_configs:
            await interaction.followup.send(
                "Nenhuma plataforma de IA esta configurada neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{index} - `{config.organization}` | model `{config.model}` | "
                f"{'ativa' if config.is_enabled else 'inativa'}"
            )
            for index, config in enumerate(platform_configs, start=1)
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Plataformas configuradas",
                lines=lines,
                empty_message="Nenhuma plataforma configurada.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="set_platform_status",
        description="Ativa ou desativa uma plataforma de IA ja configurada.",
    )
    @app_commands.choices(organization=AI_PROVIDER_CHOICES)
    async def set_platform_status(
        self,
        interaction: discord.Interaction,
        organization: app_commands.Choice[str],
        is_enabled: bool,
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        existing = await self.repository.platforms.get_platform_config(
            interaction.guild_id,
            organization.value,
        )
        if existing is None:
            platform_configs = await self.repository.platforms.list_platform_configs(interaction.guild_id)
            if not platform_configs:
                message = "Nenhuma plataforma de IA esta configurada neste servidor."
            else:
                configured_platforms = ", ".join(
                    f"{item.organization}:{item.model}" for item in platform_configs
                )
                message = (
                    f"A plataforma `{organization.value}` nao esta configurada neste servidor. "
                    f"Plataformas atuais: {configured_platforms}."
                )
            await interaction.followup.send(message, ephemeral=True)
            return

        updated = await self.repository.platforms.set_platform_enabled(
            interaction.guild_id,
            organization.value,
            is_enabled=is_enabled,
        )
        if updated is None:
            raise LookupError(
                f"Platform config {interaction.guild_id}/{organization.value} nao foi encontrada apos atualizacao."
            )

        status = "ativa" if updated.is_enabled else "inativa"
        await interaction.followup.send(
            f"Platform `{updated.organization}` agora esta {status}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="add_rule",
        description="Criar uma regra de analise por IA",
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

        rule = await self.repository.rules.upsert_rule(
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
        name="list_rules",
        description="Lista as regras de analise por IA configuradas neste servidor",
    )
    async def list_rules(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        rules = await self.repository.rules.list_rules(interaction.guild_id)
        if not rules:
            await interaction.followup.send(
                "Nenhuma regra de analise por IA esta configurada neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{rule.id} - `{rule.rule_type}` | `{rule.action_type}` | `{rule.severity}`"
                f" - {rule.violation_description}"
            )
            for rule in rules
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Regras configuradas",
                lines=lines,
                empty_message="Nenhuma regra configurada.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="remove_rule",
        description="Remove uma regra de analise por IA pelo ID",
    )
    async def remove_rule(
        self,
        interaction: discord.Interaction,
        rule_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        rule = await self.repository.rules.get_rule(rule_id)
        if rule is None or rule.guild_id != interaction.guild_id:
            rules = await self.repository.rules.list_rules(interaction.guild_id)
            if not rules:
                message = "Nenhuma regra de analise por IA esta configurada neste servidor."
            else:
                configured_rules = ", ".join(
                    f"{item.id}:{item.rule_type}/{item.severity}" for item in rules
                )
                message = (
                    f"A regra `{rule_id}` nao esta configurada neste servidor. "
                    f"Regras atuais: {configured_rules}."
                )
            await interaction.followup.send(message, ephemeral=True)
            return

        await self.repository.rules.soft_delete_rule(rule_id)

        await interaction.followup.send(
            f"Regra `{rule.id}` removida: `{rule.rule_type}` com acao `{rule.action_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="settings",
        description="Exibir a configuracao atual de analise por IA para este servidor",
    )
    async def settings(self, interaction: discord.Interaction) -> None:
        await self._defer_ephemeral(interaction)
        await self._ensure_guild(interaction)

        guild_id = interaction.guild_id
        guild = await self.repository.guilds.get_guild(guild_id)
        channel_configs = await self.repository.channels.list_channel_configs(guild_id)
        log_configs = await self.repository.audits.list_log_channel_configs(guild_id)
        platform_configs = await self.repository.platforms.list_platform_configs(guild_id)
        rules = await self.repository.rules.list_rules(guild_id)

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
                    f"{config.organization}:{config.model}{' [active]' if config.is_enabled else ''}"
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

        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Configuracao atual de analise por IA",
                lines=lines,
                empty_message="Nenhuma configuracao disponivel.",
            ),
        )
        await view.send(interaction, ephemeral=True)
