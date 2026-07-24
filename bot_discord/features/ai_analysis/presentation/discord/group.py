import discord
from discord import app_commands
from discord.ext import commands

from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
    MAX_CHANNEL_COLLECTION_MINUTES,
    MIN_CHANNEL_COLLECTION_MINUTES,
)
from bot_discord.features.ai_analysis.presentation.discord.views.settings import (
    AIAnalysisSettingsView,
)
from bot_discord.integrations.discord.choices import (
    RULE_TYPE_CHOICES,
    ACTION_CHOICES,
    LOG_TYPE_CHOICES,
    SEVERITY_CHOICES,
    AI_PROVIDER_CHOICES,
)
from bot_discord.integrations.discord.ui.admin_group import BaseAdminGroup
from bot_discord.integrations.discord.ui.pagination import (
    PaginatedEmbedView,
    paginate_lines,
)
from bot_discord.integrations.discord.permissions import (
    DiscordPermissionError,
    ensure_ai_analysis_guild_baseline,
    ensure_channel_can_be_monitored,
    ensure_channel_can_receive_logs,
    ensure_moderation_action_baseline,
)


def _parse_rule_ids(value: str) -> list[int]:
    parts = [part.strip() for part in value.replace(";", ",").split(",")]
    rule_ids: list[int] = []
    for part in parts:
        if not part:
            continue
        try:
            rule_id = int(part)
        except ValueError as exc:
            raise ValueError("Informe IDs de regras separados por virgula. Ex.: 1,2,3.") from exc
        if rule_id < 1:
            raise ValueError("IDs de regras devem ser numeros positivos.")
        rule_ids.append(rule_id)
    if not rule_ids:
        raise ValueError("Informe ao menos uma regra para monitorar o canal.")
    return list(dict.fromkeys(rule_ids))


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class AiAnalysisAdminGroup(BaseAdminGroup):
    """Administrative commands for AI analysis settings."""

    def __init__(self, service: AIAnalysisConfigurationService) -> None:
        super().__init__(
            name="ai_analysis",
            description="Configure AI analysis for this server",
            log_scope="ai_analysis",
        )
        self.service = service
        for command_name in (
            "channel_watch",
            "channel_interval",
            "channel_unwatch",
            "channel_rules_list",
            "channel_rule_add",
            "channel_rule_remove",
            "log_channel_add",
            "log_channels_list",
            "log_channel_remove",
            "model_add",
            "models_list",
            "model_status_update",
            "rule_add",
            "rules_list",
            "rule_remove",
            "action_add",
            "actions_list",
            "action_remove",
            "rule_action_add",
            "rule_actions_list",
            "rule_action_remove",
        ):
            self.remove_command(command_name)

    async def _build_setup_progress_message(self, guild_id: int) -> str:
        return await self.service.get_setup_progress_message(guild_id)

    async def _ensure_guild(self, interaction: discord.Interaction) -> None:
        """Garante a existência da guild no banco como fallback defensivo."""
        if interaction.guild is None or interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")

        await self.service.ensure_discord_guild(interaction.guild)

    @app_commands.command(
        name="channel_watch",
        description="Ativar a analise por IA para um canal de texto",
    )
    async def channel_watch(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        rule_ids: app_commands.Range[str, 1, 200],
        minutes: app_commands.Range[
            int,
            MIN_CHANNEL_COLLECTION_MINUTES,
            MAX_CHANNEL_COLLECTION_MINUTES,
        ] = 5,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            parsed_rule_ids = _parse_rule_ids(rule_ids)
            ensure_ai_analysis_guild_baseline(interaction.guild)
            ensure_channel_can_be_monitored(channel)
            config = await self.service.upsert_channel_config(
                guild_id=interaction.guild_id,
                channel_id=channel.id,
                collection_minutes=minutes,
                rule_ids=parsed_rule_ids,
            )
        except (DiscordPermissionError, LookupError, ValueError) as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        formatted_rule_ids = ", ".join(f"`{rule_id}`" for rule_id in parsed_rule_ids)
        await self._safe_followup_send(interaction, 
            (
                f"AI analysis enabled for {channel.mention} every {config.collection_minutes} minute(s) "
                f"with rule(s) {formatted_rule_ids}. "
                "A verificacao global roda a cada 1 minuto. "
                f"{await self._build_setup_progress_message(interaction.guild_id)}"
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="channel_interval",
        description="Atualize o intervalo de coleta para um canal monitorado.",
    )
    async def channel_interval(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        minutes: app_commands.Range[
            int,
            MIN_CHANNEL_COLLECTION_MINUTES,
            MAX_CHANNEL_COLLECTION_MINUTES,
        ],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            ensure_ai_analysis_guild_baseline(interaction.guild)
            ensure_channel_can_be_monitored(channel)
        except DiscordPermissionError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        config = await self.service.set_channel_interval(
            guild_id=interaction.guild_id,
            channel_id=channel.id,
            collection_minutes=minutes,
        )

        await self._safe_followup_send(interaction, 
            f"Intervalo de coleta para {channel.mention} atualizado para "
            f"{config.collection_minutes} minuto(s). A verificacao global roda a cada 1 minuto.",
            ephemeral=True,
        )

    @app_commands.command(
        name="channel_unwatch",
        description="Desativar a analise por IA para um canal monitorado",
    )
    async def channel_unwatch(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)
        guard = await self.service.remove_channel_config_checked(interaction.guild_id, channel.id)
        if not guard.allowed:
            await self._safe_followup_send(interaction, guard.message, ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            f"AI analysis disabled for {channel.mention}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="channel_rules_list",
        description="Lista as regras vinculadas a um canal monitorado.",
    )
    async def channel_rules_list(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        links = await self.service.list_channel_rule_configs(interaction.guild_id, channel.id)
        if not links:
            await self._safe_followup_send(interaction, 
                f"{channel.mention} nao possui regras vinculadas ou nao esta monitorado.",
                ephemeral=True,
            )
            return

        rules = {
            rule.id: rule
            for rule in await self.service.list_rules(interaction.guild_id)
            if rule.id is not None
        }
        lines = []
        for link in links:
            rule = rules.get(link.rule_id)
            if rule is None:
                lines.append(f"{link.id} - regra `{link.rule_id}`")
            else:
                lines.append(
                    f"{link.id} - regra `{rule.id}` `{rule.rule_type}` | `{rule.severity}`"
                )
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title=f"Regras vinculadas a #{channel.name}",
                lines=lines,
                empty_message="Nenhuma regra vinculada.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="channel_rule_add",
        description="Vincula uma regra existente a um canal monitorado.",
    )
    async def channel_rule_add(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        rule_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            ensure_ai_analysis_guild_baseline(interaction.guild)
            ensure_channel_can_be_monitored(channel)
            await self.service.add_rule_to_channel(
                guild_id=interaction.guild_id,
                channel_id=channel.id,
                rule_id=rule_id,
            )
        except (DiscordPermissionError, LookupError, ValueError) as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            f"Regra `{rule_id}` vinculada a {channel.mention}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="channel_rule_remove",
        description="Remove uma regra de um canal monitorado.",
    )
    async def channel_rule_remove(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        rule_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        await self.service.remove_rule_from_channel(
            guild_id=interaction.guild_id,
            channel_id=channel.id,
            rule_id=rule_id,
        )
        remaining_rule_ids = await self.service.list_rule_ids_for_channel(
            interaction.guild_id,
            channel.id,
        )
        if remaining_rule_ids:
            message = f"Regra `{rule_id}` removida de {channel.mention}."
        else:
            message = (
                f"Regra `{rule_id}` removida de {channel.mention}. "
                "O canal ficou sem regras e foi removido do monitoramento."
            )
        await self._safe_followup_send(interaction, message, ephemeral=True)

    @app_commands.command(
        name="log_channel_add",
        description="Configure um canal para logs das analises da IA",
    )
    @app_commands.choices(log_type=LOG_TYPE_CHOICES)
    async def log_channel_add(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        log_type: app_commands.Choice[str],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            ensure_ai_analysis_guild_baseline(interaction.guild)
            ensure_channel_can_receive_logs(channel)
        except DiscordPermissionError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        config = await self.service.upsert_log_channel_config(
            guild_id=interaction.guild_id,
            channel_id=channel.id,
            log_type=log_type.value,
        )

        await self._safe_followup_send(interaction, 
            f"Canal de log {channel.mention} configurado para eventos `{config.log_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="log_channels_list",
        description="Lista os canais de log de analise de IA configurados neste servidor",
    )
    async def log_channels_list(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        configs = await self.service.list_log_channel_configs(interaction.guild_id)
        if not configs:
            await self._safe_followup_send(interaction, 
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
        name="log_channel_remove",
        description="Remove um canal especifico da lista de logs de analise de IA",
    )
    @app_commands.choices(log_type=LOG_TYPE_CHOICES)
    async def log_channel_remove(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        log_type: app_commands.Choice[str],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        config = await self.service.get_log_channel_config(
            interaction.guild_id,
            channel.id,
            log_type.value,
        )
        if config is None:
            configs = await self.service.list_log_channel_configs(interaction.guild_id)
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
            await self._safe_followup_send(interaction, message, ephemeral=True)
            return

        await self.service.remove_log_channel_config(
            config.guild_id,
            config.channel_id,
            config.log_type,
        )

        await self._safe_followup_send(interaction, 
            f"Canal de log {channel.mention} removido da configuracao de analise de IA para `{config.log_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="model_add",
        description="Configure um modelo de IA em um provider ja cadastrado.",
    )
    @app_commands.describe(
        api_key="API key do provider. Se omitida, usa a chave ja cadastrada.",
    )
    @app_commands.choices(organization=AI_PROVIDER_CHOICES)
    async def model_add(
        self,
        interaction: discord.Interaction,
        organization: app_commands.Choice[str],
        model: app_commands.Range[str, 1, 120],
        api_key: app_commands.Range[str, 1, 300] | None = None,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            config = await self.service.upsert_model_config_with_provider_key(
                guild_id=interaction.guild_id,
                organization=organization.value,
                model=model,
                api_key=api_key,
                is_enabled=True,
            )
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            (
                f"Modelo `{config.organization}/{config.model}` configurado e marcado como ativo. "
                f"{await self._build_setup_progress_message(interaction.guild_id)}"
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="models_list",
        description="Lista os modelos de IA configurados neste servidor",
    )
    async def models_list(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        model_configs = await self.service.list_model_configs(interaction.guild_id)
        if not model_configs:
            await self._safe_followup_send(interaction, 
                "Nenhum modelo de IA esta configurado neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{config.id} - `{config.organization}` | model `{config.model}` | "
                f"{'ativa' if config.is_enabled else 'inativa'}"
            )
            for config in model_configs
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Modelos configurados",
                lines=lines,
                empty_message="Nenhum modelo configurado.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="model_status_update",
        description="Ativa ou desativa um modelo de IA ja configurado.",
    )
    async def model_status_update(
        self,
        interaction: discord.Interaction,
        model_id: app_commands.Range[int, 1, 999999999],
        is_enabled: bool,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        existing = await self.service.get_model_config_by_id(
            interaction.guild_id,
            model_id,
        )
        if existing is None:
            model_configs = await self.service.list_model_configs(interaction.guild_id)
            if not model_configs:
                message = "Nenhum modelo de IA esta configurado neste servidor."
            else:
                configured_models = ", ".join(
                    f"{item.id}:{item.organization}/{item.model}" for item in model_configs
                )
                message = (
                    f"O modelo `{model_id}` nao esta configurado neste servidor. "
                    f"Modelos atuais: {configured_models}."
                )
            await self._safe_followup_send(interaction, message, ephemeral=True)
            return

        guard, updated = await self.service.set_model_enabled_checked(
            interaction.guild_id,
            model_id,
            is_enabled=is_enabled,
        )
        if not guard.allowed:
            await self._safe_followup_send(interaction, guard.message, ephemeral=True)
            return
        if updated is None:
            raise LookupError(
                f"Model config {interaction.guild_id}/{model_id} nao foi encontrada apos atualizacao."
            )

        status = "ativa" if updated.is_enabled else "inativa"
        await self._safe_followup_send(interaction, 
            f"Modelo `{updated.id}` (`{updated.organization}` / `{updated.model}`) agora esta {status}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="rule_add",
        description="Criar uma regra de analise por IA",
    )
    @app_commands.choices(
        rule_type=RULE_TYPE_CHOICES,
        severity=SEVERITY_CHOICES,
    )
    async def rule_add(
        self,
        interaction: discord.Interaction,
        rule_type: app_commands.Choice[str],
        violation_description: app_commands.Range[str, 1, 1000],
        severity: app_commands.Choice[str],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        rule = await self.service.upsert_rule(
            guild_id=interaction.guild_id,
            rule_type=rule_type.value,
            violation_description=violation_description,
            severity=severity.value,
        )

        await self._safe_followup_send(interaction, 
            (
                f"Rule `{rule.rule_type}` saved with severity `{rule.severity}`. "
                f"{await self._build_setup_progress_message(interaction.guild_id)}"
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="rules_list",
        description="Lista as regras de analise por IA configuradas neste servidor",
    )
    async def rules_list(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        rules = await self.service.list_rules(interaction.guild_id)
        if not rules:
            await self._safe_followup_send(interaction, 
                "Nenhuma regra de analise por IA esta configurada neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{rule.id} - `{rule.rule_type}` | `{rule.severity}`"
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
        name="rule_remove",
        description="Remove uma regra de analise por IA pelo ID",
    )
    async def rule_remove(
        self,
        interaction: discord.Interaction,
        rule_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        rule = await self.service.get_rule(rule_id)
        if rule is None or rule.guild_id != interaction.guild_id:
            rules = await self.service.list_rules(interaction.guild_id)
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
            await self._safe_followup_send(interaction, message, ephemeral=True)
            return

        guard = await self.service.remove_rule_checked(interaction.guild_id, rule_id)
        if not guard.allowed:
            await self._safe_followup_send(interaction, guard.message, ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            f"Regra `{rule.id}` removida: `{rule.rule_type}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="action_add",
        description="Cria uma acao reutilizavel para regras de analise por IA.",
    )
    @app_commands.choices(action_type=ACTION_CHOICES)
    async def action_add(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 80],
        action_type: app_commands.Choice[str],
        delete_message_seconds: int | None = None,
        duration_seconds: int | None = None,
        role: discord.Role | None = None,
        message_template: str | None = None,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            ensure_ai_analysis_guild_baseline(interaction.guild)
            if action_type.value in {"ban", "kick", "mute", "add_role", "remove_role"}:
                ensure_moderation_action_baseline(
                    guild=interaction.guild,
                    action_type=action_type.value,
                    role=role,
                )
            action = await self.service.upsert_action(
                guild_id=interaction.guild_id,
                name=name,
                action_type=action_type.value,
                delete_message_seconds=delete_message_seconds,
                duration_seconds=duration_seconds,
                role_id=role.id if role is not None else None,
                message_template=message_template,
            )
        except (DiscordPermissionError, ValueError) as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            f"Acao `{action.id}` criada: `{action.name}` (`{action.action_type}`).",
            ephemeral=True,
        )

    @app_commands.command(
        name="actions_list",
        description="Lista as acoes de analise por IA configuradas neste servidor.",
    )
    async def actions_list(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        actions = await self.service.list_actions(interaction.guild_id)
        if not actions:
            await self._safe_followup_send(interaction, 
                "Nenhuma acao de analise por IA esta configurada neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{action.id} - `{action.name}` | `{action.action_type}` | "
                f"{'ativa' if action.is_enabled else 'inativa'}"
            )
            for action in actions
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Acoes configuradas",
                lines=lines,
                empty_message="Nenhuma acao configurada.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="action_remove",
        description="Remove uma acao de analise por IA pelo ID.",
    )
    async def action_remove(
        self,
        interaction: discord.Interaction,
        action_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        action = await self.service.get_action(action_id)
        if action is None or action.guild_id != interaction.guild_id:
            await self._safe_followup_send(interaction, 
                f"A acao `{action_id}` nao esta configurada neste servidor.",
                ephemeral=True,
            )
            return

        try:
            await self.service.remove_action(action_id)
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return
        await self._safe_followup_send(interaction, 
            f"Acao `{action.id}` removida: `{action.name}`.",
            ephemeral=True,
        )

    @app_commands.command(
        name="rule_action_add",
        description="Vincula uma acao existente a uma regra existente.",
    )
    async def rule_action_add(
        self,
        interaction: discord.Interaction,
        rule_id: app_commands.Range[int, 1, 999999999],
        action_id: app_commands.Range[int, 1, 999999999],
        execution_order: app_commands.Range[int, 1, 100] = 1,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            link = await self.service.link_action_to_rule(
                guild_id=interaction.guild_id,
                rule_id=rule_id,
                action_id=action_id,
                execution_order=execution_order,
            )
        except (LookupError, ValueError) as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        await self._safe_followup_send(interaction, 
            (
                f"Vinculo `{link.id}` criado: regra `{link.rule_id}` -> "
                f"acao `{link.action_id}` na ordem `{link.execution_order}`."
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="rule_actions_list",
        description="Lista os vinculos entre regras e acoes.",
    )
    async def rule_actions_list(
        self,
        interaction: discord.Interaction,
        rule_id: int | None = None,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        rule_actions = await self.service.list_rule_actions(interaction.guild_id, rule_id)
        if not rule_actions:
            await self._safe_followup_send(interaction, 
                "Nenhum vinculo entre regra e acao esta configurado neste servidor.",
                ephemeral=True,
            )
            return

        lines = [
            (
                f"{item.rule_action.id} - regra `{item.rule_action.rule_id}` -> "
                f"acao `{item.action.id}` `{item.action.name}`/`{item.action.action_type}` "
                f"(ordem {item.rule_action.execution_order})"
            )
            for item in rule_actions
        ]
        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title="Vinculos regra-acao",
                lines=lines,
                empty_message="Nenhum vinculo configurado.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="rule_action_remove",
        description="Remove um vinculo entre regra e acao pelo ID do vinculo.",
    )
    async def rule_action_remove(
        self,
        interaction: discord.Interaction,
        rule_action_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)

        try:
            await self.service.unlink_rule_action(interaction.guild_id, rule_action_id)
        except (LookupError, ValueError) as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return
        await self._safe_followup_send(interaction, 
            f"Vinculo regra-acao `{rule_action_id}` removido.",
            ephemeral=True,
        )

    @app_commands.command(
        name="settings",
        description="Exibir a configurações atuais de análise por IA.",
    )
    async def settings(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)
        view = AIAnalysisSettingsView(
            author_id=interaction.user.id,
            service=self.service,
            guild_id=interaction.guild_id,
        )
        await view.send(interaction)


async def setup(bot: commands.Bot) -> None:
    bot.tree.add_command(AiAnalysisAdminGroup(AIAnalysisConfigurationService(bot.dependencies.repository)))
