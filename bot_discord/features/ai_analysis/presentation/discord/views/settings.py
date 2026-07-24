from string import Formatter

import discord

from bot_discord.features.ai_analysis.application.dto import AIAnalysisSettingsSnapshot
from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
    MAX_CHANNEL_COLLECTION_MINUTES,
    MIN_CHANNEL_COLLECTION_MINUTES,
)
from bot_discord.integrations.discord.ui.interaction import (
    safe_defer,
    safe_followup_send,
    safe_refresh_view,
    safe_send_message,
)
from bot_discord.integrations.discord.permissions import (
    DiscordPermissionError,
    ensure_ai_analysis_guild_baseline,
    ensure_channel_can_be_monitored,
    ensure_channel_can_receive_logs,
    ensure_moderation_action_baseline,
)
from bot_discord.integrations.discord.choices import (
    ACTION_CHOICES,
    AI_PROVIDER_CHOICES,
    LOG_TYPE_CHOICES,
    NOTIFICATION_DELIVERY_CHOICES,
    RULE_TYPE_CHOICES,
    SEVERITY_CHOICES,
)
from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisChannelConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisProviderConfig,
    AIAnalysisModelConfig,
    AIAnalysisRuleAction,
    AIAnalysisRuleConfig,
)


AI_ANALYSIS_SETTINGS_SCOPE = "ai_analysis.settings"
NOTIFICATION_TEMPLATE_TAGS: tuple[str, ...] = (
    "guild_id",
    "guild_name",
    "user_id",
    "user_name",
    "user_mention",
    "channel_id",
    "channel_mention",
    "message_id",
    "message_content",
    "message_ids",
    "violation_messages_count",
    "rule_id",
    "rule_type",
    "rule_description",
    "severity",
    "rationale",
    "reason",
)


class ModerationActionError(RuntimeError):
    pass


def format_notification_template_tags() -> str:
    tags = ", ".join(f"`{{{tag}}}`" for tag in NOTIFICATION_TEMPLATE_TAGS)
    return f"Tags disponiveis para notification: {tags}."


def validate_notification_template(template: str) -> None:
    try:
        invalid_tags: set[str] = set()
        for _, field_name, format_spec, conversion in Formatter().parse(template):
            if not field_name:
                continue
            if field_name not in NOTIFICATION_TEMPLATE_TAGS:
                invalid_tags.add(field_name)
            if format_spec or conversion:
                raise ModerationActionError(
                    "Template de notification aceita apenas tags simples como `{user_mention}`."
                )
    except ValueError as exc:
        raise ModerationActionError("Template de notification invalido.") from exc

    if invalid_tags:
        tags = ", ".join(f"`{{{tag}}}`" for tag in sorted(invalid_tags))
        raise ModerationActionError(f"Template usa tag desconhecida: {tags}.")


class ManagedView(discord.ui.View):
    _interaction_scope = "ai_analysis.settings"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.service = service
        self.guild_id = guild_id
        self.settings_view = settings_view
        self.message: discord.Message | None = None
        self.discord_guild: discord.Guild | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        self.discord_guild = interaction.guild
        if interaction.user.id != self.author_id:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Apenas quem executou o comando pode usar este painel.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True

        if self.message is not None:
            await self.message.edit(view=self)

    async def _send_panel(
        self,
        interaction: discord.Interaction,
        *,
        embed: discord.Embed,
    ) -> None:
        self.discord_guild = interaction.guild
        sent = await safe_send_message(
            self._interaction_scope,
            interaction,
            embed=embed,
            view=self,
            ephemeral=True,
        )
        if not sent:
            return
        self.message = await interaction.original_response()

    async def _refresh_message(self) -> None:
        if self.message is None:
            return
        await self.message.edit(embed=await self.build_embed(), view=self)

    async def build_embed(self) -> discord.Embed:
        raise NotImplementedError


class ProviderCreateModal(discord.ui.Modal, title="Cadastrar provider de IA"):
    provider = discord.ui.Label(
        text="Provider",
        component=discord.ui.Select(
            placeholder="Selecione um provider",
            options=[
                discord.SelectOption(label=choice.name, value=choice.value)
                for choice in AI_PROVIDER_CHOICES
            ],
            min_values=1,
            max_values=1,
        ),
    )
    api_key = discord.ui.TextInput(
        label="API key",
        min_length=1,
        max_length=300,
        style=discord.TextStyle.paragraph,
        placeholder="Cole a chave do provider",
    )

    def __init__(
        self,
        *,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__()
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        provider = self.provider.component.values[0]
        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        try:
            provider_config = await self.service.upsert_provider_config(
                guild_id=self.guild_id,
                organization=provider,
                api_key=str(self.api_key),
            )
        except ValueError as exc:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            f"Provider `{provider_config.organization}` salvo.",
            ephemeral=True,
        )


class ProviderConfigModal(discord.ui.Modal, title="Atualizar provider de IA"):
    api_key = discord.ui.TextInput(
        label="API key",
        min_length=1,
        max_length=300,
        style=discord.TextStyle.paragraph,
        placeholder="Cole a nova chave do provider",
    )

    def __init__(
        self,
        *,
        provider: AIAnalysisProviderConfig,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__()
        self.provider = provider
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        try:
            provider_config = await self.service.upsert_provider_config(
                guild_id=self.guild_id,
                organization=self.provider.organization,
                api_key=str(self.api_key),
            )
        except ValueError as exc:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            f"Provider `{provider_config.organization}` atualizado.",
            ephemeral=True,
        )


class ModelCreateModal(discord.ui.Modal, title="Cadastrar modelo de IA"):
    model = discord.ui.TextInput(
        label="Modelo",
        min_length=1,
        max_length=120,
        placeholder="Ex.: gpt-4.1-mini",
    )

    def __init__(
        self,
        *,
        providers: list[AIAnalysisProviderConfig],
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__()
        self.providers = providers
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view
        self.provider = discord.ui.Label(
            text="Provider",
            component=discord.ui.Select(
                placeholder="Selecione um provider",
                options=[
                    discord.SelectOption(
                        label=_truncate_component_text(provider.organization),
                        value=provider.organization,
                    )
                    for provider in providers[:25]
                ],
                min_values=1,
                max_values=1,
            ),
        )
        self.add_item(self.provider)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        provider = self.provider.component.values[0]
        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        try:
            model_config = await self.service.upsert_model_config(
                guild_id=self.guild_id,
                organization=provider,
                model=str(self.model),
                is_enabled=True,
            )
        except ValueError as exc:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            f"Modelo `{model_config.organization}/{model_config.model}` salvo e marcado como ativo.",
            ephemeral=True,
        )


class ModelConfigModal(discord.ui.Modal, title="Atualizar modelo de IA"):
    model = discord.ui.TextInput(
        label="Modelo",
        min_length=1,
        max_length=120,
        placeholder="Ex.: gpt-4.1-mini",
    )

    def __init__(
        self,
        *,
        provider: str,
        model_id: int | None,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        existing: AIAnalysisModelConfig | None = None,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__()
        self.provider = provider
        self.model_id = model_id
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view
        if existing is not None:
            self.model.default = existing.model

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        try:
            config = await self.service.upsert_model_config(
                guild_id=self.guild_id,
                organization=self.provider,
                model=str(self.model),
                is_enabled=True,
                model_id=self.model_id,
            )
        except ValueError as exc:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            f"Modelo `{config.organization}/{config.model}` salvo e marcado como ativo.",
            ephemeral=True,
        )


class BaseActionConfigModal(discord.ui.Modal):
    def __init__(
        self,
        *,
        title: str,
        action_type: str,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        action_id: int | None = None,
        existing_action: AIAnalysisActionConfig | None = None,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__(title=title)
        self.action_id = action_id
        self.action_type = action_type
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view
        self.name = discord.ui.TextInput(
            label="Nome da acao",
            min_length=1,
            max_length=80,
            placeholder="Ex.: Mute 1h" if action_type == "mute" else "Ex.: Acao de moderacao",
            default=existing_action.name if existing_action is not None else None,
        )
        self.add_item(self.name)

    async def _save_action(
        self,
        interaction: discord.Interaction,
        *,
        delete_message_seconds: int | None = None,
        duration_seconds: int | None = None,
        role_id: int | None = None,
        message_template: str | None = None,
        notification_delivery: str = "channel",
    ) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        try:
            ensure_ai_analysis_guild_baseline(interaction.guild)
            if self.action_type in {"ban", "kick", "mute", "add_role", "remove_role"}:
                guild = interaction.guild
                role = guild.get_role(role_id) if guild is not None and role_id is not None else None
                ensure_moderation_action_baseline(
                    guild=guild,
                    action_type=self.action_type,
                    role=role,
                )
            action = await self.service.upsert_action(
                guild_id=self.guild_id,
                name=str(self.name),
                action_type=self.action_type,
                delete_message_seconds=delete_message_seconds,
                duration_seconds=duration_seconds,
                role_id=role_id,
                message_template=message_template,
                notification_delivery=notification_delivery,
                action_id=self.action_id,
            )
        except (DiscordPermissionError, ValueError) as exc:
            error_message = str(exc)
            if self.action_type == "notification":
                error_message = f"{error_message}\n{format_notification_template_tags()}"
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                error_message,
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        message = f"Acao `{action.name}` salva como `{action.action_type}`."
        if action.action_type == "notification":
            message = f"{message}\n{format_notification_template_tags()}"
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            message,
            ephemeral=True,
        )


class BanActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        existing_action = kwargs.get("existing_action")
        super().__init__(
            title="Configurar acao ban",
            action_type="ban",
            **kwargs,
        )
        self.delete_message_seconds = discord.ui.TextInput(
            label="Segundos de mensagens para apagar",
            required=False,
            min_length=1,
            max_length=6,
            placeholder="0 a 604800. Padrao: 86400",
            default=(
                str(existing_action.delete_message_seconds)
                if existing_action is not None and existing_action.delete_message_seconds is not None
                else None
            ),
        )
        self.add_item(self.delete_message_seconds)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            delete_message_seconds = (
                int(str(self.delete_message_seconds))
                if str(self.delete_message_seconds).strip()
                else None
            )
        except ValueError:
            await interaction.response.send_message(
                "Informe um numero valido de segundos para apagar mensagens.",
                ephemeral=True,
            )
            return
        await self._save_action(
            interaction,
            delete_message_seconds=delete_message_seconds,
        )


class KickActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        super().__init__(
            title="Configurar acao kick",
            action_type="kick",
            **kwargs,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._save_action(interaction)


class MuteActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        existing_action = kwargs.get("existing_action")
        super().__init__(
            title="Configurar acao mute",
            action_type="mute",
            **kwargs,
        )
        self.duration_seconds = discord.ui.TextInput(
            label="Duracao do mute em segundos",
            required=False,
            min_length=1,
            max_length=7,
            placeholder="1 a 2419200. Padrao: 3600",
            default=(
                str(existing_action.duration_seconds)
                if existing_action is not None and existing_action.duration_seconds is not None
                else None
            ),
        )
        self.add_item(self.duration_seconds)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            duration_seconds = (
                int(str(self.duration_seconds))
                if str(self.duration_seconds).strip()
                else None
            )
        except ValueError:
            await interaction.response.send_message(
                "Informe um numero valido de segundos para o mute.",
                ephemeral=True,
            )
            return
        await self._save_action(
            interaction,
            duration_seconds=duration_seconds,
        )


class AddRoleActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        existing_action = kwargs.get("existing_action")
        super().__init__(
            title="Configurar acao add_role",
            action_type="add_role",
            **kwargs,
        )
        self.role_id = discord.ui.TextInput(
            label="ID do cargo a adicionar",
            min_length=1,
            max_length=30,
            placeholder="Ex.: 123456789012345678",
            default=(
                str(existing_action.role_id)
                if existing_action is not None and existing_action.role_id is not None
                else None
            ),
        )
        self.add_item(self.role_id)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            role_id = int(str(self.role_id).strip())
        except ValueError:
            await interaction.response.send_message(
                "Informe um ID de cargo valido.",
                ephemeral=True,
            )
            return
        await self._save_action(interaction, role_id=role_id)


class RemoveRoleActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        existing_action = kwargs.get("existing_action")
        super().__init__(
            title="Configurar acao remove_role",
            action_type="remove_role",
            **kwargs,
        )
        self.role_id = discord.ui.TextInput(
            label="ID do cargo a remover",
            min_length=1,
            max_length=30,
            placeholder="Ex.: 123456789012345678",
            default=(
                str(existing_action.role_id)
                if existing_action is not None and existing_action.role_id is not None
                else None
            ),
        )
        self.add_item(self.role_id)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            role_id = int(str(self.role_id).strip())
        except ValueError:
            await interaction.response.send_message(
                "Informe um ID de cargo valido.",
                ephemeral=True,
            )
            return
        await self._save_action(interaction, role_id=role_id)


class DeleteViolationMessagesActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        super().__init__(
            title="Configurar acao delete_violation_messages",
            action_type="delete_violation_messages",
            **kwargs,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._save_action(interaction)


class NotificationActionConfigModal(BaseActionConfigModal):
    def __init__(self, **kwargs) -> None:
        existing_action = kwargs.get("existing_action")
        super().__init__(
            title="Configurar acao notification",
            action_type="notification",
            **kwargs,
        )
        selected_delivery = (
            existing_action.notification_delivery
            if existing_action is not None
            else "channel"
        )
        self.notification_delivery = discord.ui.Label(
            text="Destino da notificacao",
            component=discord.ui.Select(
                placeholder="Selecione onde enviar",
                options=[
                    discord.SelectOption(
                        label=choice.name,
                        value=choice.value,
                        default=choice.value == selected_delivery,
                    )
                    for choice in NOTIFICATION_DELIVERY_CHOICES
                ],
                min_values=1,
                max_values=1,
            ),
        )
        self.message_template = discord.ui.TextInput(
            label="Mensagem da notificacao",
            min_length=1,
            max_length=1000,
            style=discord.TextStyle.paragraph,
            placeholder="Ex.: {user_mention}, sua mensagem violou: {rule_description}",
            default=existing_action.message_template if existing_action is not None else None,
        )
        self.add_item(self.notification_delivery)
        self.add_item(self.message_template)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        message_template = str(self.message_template).strip()
        try:
            validate_notification_template(message_template)
        except ModerationActionError as exc:
            await interaction.response.send_message(
                f"{exc}\n{format_notification_template_tags()}",
                ephemeral=True,
            )
            return
        await self._save_action(
            interaction,
            message_template=message_template,
            notification_delivery=self.notification_delivery.component.values[0],
        )


ACTION_CONFIG_MODAL_BY_TYPE = {
    "ban": BanActionConfigModal,
    "kick": KickActionConfigModal,
    "mute": MuteActionConfigModal,
    "add_role": AddRoleActionConfigModal,
    "remove_role": RemoveRoleActionConfigModal,
    "delete_violation_messages": DeleteViolationMessagesActionConfigModal,
    "notification": NotificationActionConfigModal,
}


class RuleConfigModal(discord.ui.Modal, title="Configurar regra de analise"):
    def __init__(
        self,
        *,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        rule_id: int | None = None,
        selected_rule_type: str | None = None,
        selected_severity: str | None = None,
        existing_description: str | None = None,
        actions: list[AIAnalysisActionConfig] | None = None,
        selected_action_ids: list[int] | None = None,
        panel_view: ManagedView | None = None,
    ) -> None:
        super().__init__()
        self.rule_id = rule_id
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        self.panel_view = panel_view
        self.actions = actions or []
        selected_action_ids = selected_action_ids or []
        self.rule_type = discord.ui.Label(
            text="Tipo da regra",
            component=discord.ui.Select(
                placeholder="Selecione o tipo da regra",
                options=[
                    discord.SelectOption(
                        label=choice.name,
                        value=choice.value,
                        default=choice.value == selected_rule_type,
                    )
                    for choice in RULE_TYPE_CHOICES
                ],
                min_values=1,
                max_values=1,
            ),
        )
        self.rule_actions = discord.ui.Label(
            text="Acoes da regra",
            component=discord.ui.Select(
                placeholder="Selecione uma ou mais acoes",
                options=[
                    discord.SelectOption(
                        label=_truncate_component_text(f"{action.name} | {action.action_type}"),
                        value=str(action.id),
                        default=action.id in selected_action_ids,
                    )
                    for action in self.actions[:25]
                    if action.id is not None
                ],
                min_values=1,
                max_values=max(1, min(len(self.actions), 25)),
            ),
        )
        self.severity = discord.ui.Label(
            text="Severidade",
            component=discord.ui.Select(
                placeholder="Selecione a severidade",
                options=[
                    discord.SelectOption(
                        label=choice.name,
                        value=choice.value,
                        default=choice.value == selected_severity,
                    )
                    for choice in SEVERITY_CHOICES
                ],
                min_values=1,
                max_values=1,
            ),
        )
        self.violation_description = discord.ui.TextInput(
            label="Descricao da violacao",
            min_length=1,
            max_length=1000,
            style=discord.TextStyle.paragraph,
            placeholder="Explique o que a IA deve identificar.",
            default=existing_description,
        )
        self.add_item(self.rule_type)
        self.add_item(self.rule_actions)
        self.add_item(self.severity)
        self.add_item(self.violation_description)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        if not await safe_defer(AI_ANALYSIS_SETTINGS_SCOPE, interaction, ephemeral=True, thinking=True):
            return

        rule = await self.service.upsert_rule(
            guild_id=self.guild_id,
            rule_type=self.rule_type.component.values[0],
            violation_description=str(self.violation_description),
            severity=self.severity.component.values[0],
            rule_id=self.rule_id,
        )
        if rule.id is None:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                "Nao foi possivel identificar a regra salva para vincular as acoes.",
                ephemeral=True,
            )
            return
        try:
            await self.service.replace_rule_actions(
                guild_id=self.guild_id,
                rule_id=rule.id,
                action_ids=[int(value) for value in self.rule_actions.component.values],
            )
        except ValueError as exc:
            await safe_followup_send(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if self.panel_view is not None:
            await self.panel_view._refresh_message()
        await safe_followup_send(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            f"Regra `{rule.rule_type}` salva com severidade `{rule.severity}`.",
            ephemeral=True,
        )


class ExistingWatchedChannelSelect(discord.ui.Select["ChannelActionView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um canal monitorado",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_existing_channel_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class LogChannelSelect(discord.ui.ChannelSelect["LogAddView"]):
    def __init__(self) -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text],
            placeholder="Selecione um canal de log",
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel = self.values[0]
        self.view.selected_channel_id = channel.id
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class LogTypeSelect(discord.ui.Select["LogAddView"]):
    def __init__(self, selected_log_type: str | None = None) -> None:
        super().__init__(
            placeholder="Selecione o tipo de log",
            options=[
                discord.SelectOption(
                    label=choice.name,
                    value=choice.value,
                    default=choice.value == selected_log_type,
                )
                for choice in LOG_TYPE_CHOICES
            ],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_log_type = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingLogConfigSelect(discord.ui.Select["LogRemoveView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma configuracao de log existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel_id, log_type = self.values[0].split(":", maxsplit=1)
        self.view.selected_existing_channel_id = int(channel_id)
        self.view.selected_existing_log_type = log_type
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingProviderSelect(discord.ui.Select["ProviderActionView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um provider existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_provider_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingModelSelect(discord.ui.Select["ModelActionView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um modelo existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_model_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingRuleSelect(discord.ui.Select["RuleActionView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma regra existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view.select_rule(interaction, int(self.values[0]))


class ExistingActionSelect(discord.ui.Select["ActionActionView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma acao existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_action_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingRuleActionSelect(discord.ui.Select["RuleActionLinkRemoveView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um vinculo regra-acao",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_rule_action_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ChannelEditorChannelSelect(discord.ui.ChannelSelect["ChannelEditorView"]):
    def __init__(self) -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text],
            placeholder="Selecione ou digite o nome do canal",
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel = self.values[0]
        existing = await self.view.service.get_channel_config(self.view.guild_id, channel.id)
        if existing is not None and self.view.original_channel_id is None:
            await interaction.response.send_message(
                "Este canal ja esta monitorado. Use a opcao Atualizar para editar intervalo e regras.",
                ephemeral=True,
            )
            return

        self.view.selected_channel_id = channel.id
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ChannelEditorRuleSelect(discord.ui.Select["ChannelEditorView"]):
    def __init__(
        self,
        options: list[discord.SelectOption],
        *,
        max_values: int,
    ) -> None:
        super().__init__(
            placeholder="Marque/desmarque regras desta pagina",
            options=options,
            min_values=0,
            max_values=max_values,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        page_rule_ids = {rule.id for rule in self.view.current_page_rules if rule.id is not None}
        self.view.selected_rule_ids.difference_update(page_rule_ids)
        self.view.selected_rule_ids.update(int(value) for value in self.values)
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ChannelIntervalModal(discord.ui.Modal, title="Editar intervalo do canal"):
    minutes = discord.ui.TextInput(
        label="Intervalo em minutos",
        min_length=1,
        max_length=3,
        placeholder="Ex.: 5 (minimo 2)",
    )

    def __init__(self, view: "ChannelEditorView") -> None:
        super().__init__()
        self.view = view
        self.minutes.default = str(view.collection_minutes)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.view.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        try:
            minutes = int(str(self.minutes))
        except ValueError:
            await interaction.response.send_message(
                "Informe um numero inteiro entre 2 e 120.",
                ephemeral=True,
            )
            return

        if not MIN_CHANNEL_COLLECTION_MINUTES <= minutes <= MAX_CHANNEL_COLLECTION_MINUTES:
            await interaction.response.send_message(
                "O intervalo deve estar entre 2 e 120 minutos. "
                "A verificacao global roda a cada 1 minuto.",
                ephemeral=True,
            )
            return

        self.view.collection_minutes = minutes
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


def _resolve_text_channel(
    guild: discord.Guild | None,
    channel_id: int,
) -> discord.TextChannel | None:
    if guild is None:
        return None
    channel = guild.get_channel(channel_id)
    return channel if isinstance(channel, discord.TextChannel) else None


def _format_channel_category(channel: discord.TextChannel | None) -> str:
    if channel is None:
        return "categoria desconhecida"
    return channel.category.name if channel.category is not None else "sem categoria"


def _format_channel_option_label(config: AIAnalysisChannelConfig, guild: discord.Guild | None) -> str:
    channel = _resolve_text_channel(guild, config.channel_id)
    if channel is None:
        return f"#{config.channel_id} | {config.collection_minutes}m"
    return _truncate_component_text(
        f"{_format_channel_category(channel)} / #{channel.name} | {config.collection_minutes}m"
    )


def _build_watched_channel_lines(
    configs: list[AIAnalysisChannelConfig],
    guild: discord.Guild | None = None,
) -> list[str]:
    return [
        (
            f"<#{config.channel_id}> | categoria `{_format_channel_category(_resolve_text_channel(guild, config.channel_id))}` "
            f"| intervalo `{config.collection_minutes}m`"
        )
        for config in configs
    ]


def _build_existing_channel_options(
    configs: list[AIAnalysisChannelConfig],
    guild: discord.Guild | None = None,
) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_format_channel_option_label(config, guild),
            value=str(config.channel_id),
            description=_truncate_component_text(
                f"Categoria: {_format_channel_category(_resolve_text_channel(guild, config.channel_id))}"
            ),
        )
        for config in configs[:25]
    ]


class ChannelEditorView(ManagedView):
    _interaction_scope = "ai_analysis.settings.channels"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
        rules: list[AIAnalysisRuleConfig],
        original_channel_id: int | None = None,
        collection_minutes: int = 5,
        selected_rule_ids: set[int] | None = None,
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.rules = [rule for rule in rules if rule.id is not None]
        self.original_channel_id = original_channel_id
        self.selected_channel_id = original_channel_id
        self.collection_minutes = collection_minutes
        self.selected_rule_ids = selected_rule_ids or set()
        self.rule_page = 0
        self.rule_pages_count = max(1, (len(self.rules) + 24) // 25)
        self.current_page_rules: list[AIAnalysisRuleConfig] = []
        self.channel_select: ChannelEditorChannelSelect | None = None
        self.rule_select: ChannelEditorRuleSelect | None = None
        if self.original_channel_id is None:
            self.channel_select = ChannelEditorChannelSelect()
            self.add_item(self.channel_select)
        self._hydrate_rule_select()

    def _hydrate_rule_select(self) -> None:
        if self.rule_select is not None:
            self.remove_item(self.rule_select)
            self.rule_select = None

        self.rule_pages_count = max(1, (len(self.rules) + 24) // 25)
        self.rule_page = min(self.rule_page, self.rule_pages_count - 1)
        start = self.rule_page * 25
        self.current_page_rules = self.rules[start : start + 25]
        if not self.current_page_rules:
            self.previous_rule_page_button.disabled = True
            self.next_rule_page_button.disabled = True
            return

        options = [
            discord.SelectOption(
                label=_truncate_component_text(f"{rule.id} - {rule.rule_type}/{rule.severity}"),
                value=str(rule.id),
                description=_truncate_component_text(rule.violation_description),
                default=rule.id in self.selected_rule_ids,
            )
            for rule in self.current_page_rules
            if rule.id is not None
        ]
        self.rule_select = ChannelEditorRuleSelect(options, max_values=len(options))
        self.add_item(self.rule_select)
        self.previous_rule_page_button.disabled = self.rule_page <= 0
        self.next_rule_page_button.disabled = self.rule_page >= self.rule_pages_count - 1

    def _selected_channel_value(self) -> str:
        if self.selected_channel_id is None:
            return "Nenhum canal selecionado."
        channel = _resolve_text_channel(self.discord_guild, self.selected_channel_id)
        if channel is None:
            return f"<#{self.selected_channel_id}>"
        return f"<#{channel.id}> | categoria `{_format_channel_category(channel)}`"

    def _selected_rule_lines(self) -> list[str]:
        rules_by_id = {rule.id: rule for rule in self.rules if rule.id is not None}
        lines: list[str] = []
        for rule_id in sorted(self.selected_rule_ids):
            rule = rules_by_id.get(rule_id)
            if rule is None:
                lines.append(f"`{rule_id}`")
            else:
                lines.append(f"`{rule.id}` {rule.rule_type}/{rule.severity}")
        return lines

    async def build_embed(self) -> discord.Embed:
        self._hydrate_rule_select()
        action = "Atualizar" if self.original_channel_id is not None else "Cadastrar"
        embed = discord.Embed(
            title=f"{action} canal monitorado",
            description=(
                "Selecione o canal, ajuste o intervalo e marque as regras. "
                "O intervalo minimo e 2 minutos; a verificacao global roda a cada 1 minuto. "
                "A selecao de regras e preservada ao trocar de pagina."
            ),
            colour=discord.Colour.blurple(),
        )
        embed.add_field(name="Canal", value=self._selected_channel_value(), inline=False)
        embed.add_field(name="Intervalo", value=f"`{self.collection_minutes}m`", inline=True)
        embed.add_field(
            name="Pagina de regras",
            value=f"`{self.rule_page + 1}/{self.rule_pages_count}`",
            inline=True,
        )
        embed.add_field(
            name="Regras selecionadas",
            value=_build_embed_field_value(
                self._selected_rule_lines(),
                empty_message="Nenhuma regra selecionada.",
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Intervalo", style=discord.ButtonStyle.secondary, row=2)
    async def interval_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(ChannelIntervalModal(self))

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=2)
    async def previous_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page = max(0, self.rule_page - 1)
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.secondary, row=2)
    async def next_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page = min(self.rule_pages_count - 1, self.rule_page + 1)
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Salvar", style=discord.ButtonStyle.success, row=3)
    async def save_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal antes de salvar.",
                ephemeral=True,
            )
            return
        if not self.selected_rule_ids:
            await interaction.response.send_message(
                "Selecione ao menos uma regra antes de salvar.",
                ephemeral=True,
            )
            return

        if self.original_channel_id is None:
            existing = await self.service.get_channel_config(self.guild_id, self.selected_channel_id)
            if existing is not None:
                await interaction.response.send_message(
                    "Este canal ja esta monitorado. Use a opcao Atualizar para editar intervalo e regras.",
                    ephemeral=True,
                )
                return

        if not await safe_defer(self._interaction_scope, interaction, ephemeral=True, thinking=True):
            return

        try:
            guild = interaction.guild or self.discord_guild
            channel = _resolve_text_channel(guild, self.selected_channel_id)
            ensure_ai_analysis_guild_baseline(guild)
            ensure_channel_can_be_monitored(channel)
            config = await self.service.upsert_channel_config(
                guild_id=self.guild_id,
                channel_id=self.selected_channel_id,
                collection_minutes=self.collection_minutes,
                rule_ids=sorted(self.selected_rule_ids),
            )
        except (DiscordPermissionError, LookupError, ValueError) as exc:
            await safe_followup_send(
                self._interaction_scope,
                interaction,
                str(exc),
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        await self._go_back(interaction)
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Canal <#{config.channel_id}> salvo com {len(self.selected_rule_ids)} regra(s).",
            ephemeral=True,
        )

    async def _go_back(self, interaction: discord.Interaction) -> None:
        view = ChannelManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=3)
    async def back_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._go_back(interaction)


class ChannelManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.channels"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )

    async def _replace_with(
        self,
        interaction: discord.Interaction,
        view: ManagedView,
    ) -> None:
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_channel_configs(self.guild_id)
        watched_lines = _build_watched_channel_lines(configs, self.discord_guild)
        embed = discord.Embed(
            title="Configurar canais monitorados",
            description="Escolha a acao que deseja executar para os canais monitorados.",
            colour=discord.Colour.blurple(),
        )
        embed.add_field(
            name="Canais atuais",
            value=_build_embed_field_value(watched_lines, empty_message="Nenhum canal monitorado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar", style=discord.ButtonStyle.success)
    async def create_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        rules = await self.service.list_rules(self.guild_id)
        if not rules:
            await interaction.response.send_message(
                "Crie ao menos uma regra antes de cadastrar um canal monitorado.",
                ephemeral=True,
            )
            return

        view = ChannelEditorView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
            rules=rules,
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    @discord.ui.button(label="Atualizar", style=discord.ButtonStyle.primary)
    async def update_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ChannelUpdateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ChannelRemoveView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )


class ChannelSubView(ManagedView):
    _interaction_scope = "ai_analysis.settings.channels"

    async def _go_back(self, interaction: discord.Interaction) -> None:
        view = ChannelManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=2)
    async def back_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._go_back(interaction)


class ChannelActionView(ChannelSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_existing_channel_id: int | None = None
        self.existing_channel_select: ExistingWatchedChannelSelect | None = None
        self._hydrate_existing_channel_select([])

    def _hydrate_existing_channel_select(self, configs: list[AIAnalysisChannelConfig]) -> None:
        if self.existing_channel_select is not None:
            self.remove_item(self.existing_channel_select)
            self.existing_channel_select = None

        if not configs:
            return

        self.existing_channel_select = ExistingWatchedChannelSelect(
            _build_existing_channel_options(configs, self.discord_guild)
        )
        self.add_item(self.existing_channel_select)

    def _selected_channel_value(self) -> str:
        if self.selected_existing_channel_id is None:
            return "Nenhum canal monitorado selecionado."
        return f"<#{self.selected_existing_channel_id}>"

    async def _build_action_embed(
        self,
        *,
        title: str,
        description: str,
        colour: discord.Colour,
    ) -> discord.Embed:
        configs = await self.service.list_channel_configs(self.guild_id)
        self._hydrate_existing_channel_select(configs)
        watched_lines = _build_watched_channel_lines(configs, self.discord_guild)
        embed = discord.Embed(
            title=title,
            description=description,
            colour=colour,
        )
        embed.add_field(
            name="Canal selecionado",
            value=self._selected_channel_value(),
            inline=False,
        )
        embed.add_field(
            name="Canais atuais",
            value=_build_embed_field_value(watched_lines, empty_message="Nenhum canal monitorado."),
            inline=False,
        )
        return embed


class ChannelUpdateView(ChannelActionView):
    async def build_embed(self) -> discord.Embed:
        return await self._build_action_embed(
            title="Atualizar canal monitorado",
            description="Selecione um canal ja monitorado para editar intervalo e regras.",
            colour=discord.Colour.blurple(),
        )

    @discord.ui.button(label="Editar canal", style=discord.ButtonStyle.primary, row=1)
    async def edit_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal monitorado antes de editar o intervalo.",
                ephemeral=True,
            )
            return

        existing = await self.service.get_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
        )
        if existing is None:
            await interaction.response.send_message(
                "O canal selecionado nao esta mais monitorado.",
                ephemeral=True,
            )
            return

        rules = await self.service.list_rules(self.guild_id)
        if not rules:
            await interaction.response.send_message(
                "Crie ao menos uma regra antes de atualizar um canal monitorado.",
                ephemeral=True,
            )
            return
        selected_rule_ids = await self.service.list_rule_ids_for_channel(
            self.guild_id,
            existing.channel_id,
        )

        view = ChannelEditorView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
            rules=rules,
            original_channel_id=existing.channel_id,
            collection_minutes=existing.collection_minutes,
            selected_rule_ids=set(selected_rule_ids),
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )


class ChannelRemoveView(ChannelActionView):
    async def build_embed(self) -> discord.Embed:
        return await self._build_action_embed(
            title="Remover canal monitorado",
            description="Selecione um canal monitorado para remover da coleta.",
            colour=discord.Colour.red(),
        )

    @discord.ui.button(label="Remover canal", style=discord.ButtonStyle.danger, row=1)
    async def remove_channel_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal monitorado antes de remover.",
                ephemeral=True,
            )
            return

        await self.service.remove_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
        )
        self.selected_existing_channel_id = None
        await self.settings_view.refresh_message()
        if not await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        ):
            return
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            "Canal removido do monitoramento.",
            ephemeral=True,
        )


def _truncate_component_text(value: str, limit: int = 100) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _build_embed_field_value(
    lines: list[str],
    *,
    empty_message: str,
    limit: int = 1024,
) -> str:
    if not lines:
        return empty_message

    visible: list[str] = []
    remaining = len(lines)
    for line in lines:
        suffix = f"\n... e mais {remaining - 1} item(ns)" if remaining > 1 else ""
        candidate = "\n".join([*visible, line])
        if len(candidate + suffix) > limit:
            break
        visible.append(line)
        remaining -= 1

    if visible:
        value = "\n".join(visible)
        if remaining > 0:
            value += f"\n... e mais {remaining} item(ns)"
        return value

    first = lines[0]
    suffix = f"\n... e mais {len(lines) - 1} item(ns)" if len(lines) > 1 else ""
    return first[: limit - len(suffix) - 3] + "..." + suffix


def _build_missing_required_setup_steps(status) -> list[str]:
    return status.missing_required_setup_steps


def _build_log_lines(configs: list[AIAnalysisLogChannelConfig]) -> list[str]:
    return [f"<#{config.channel_id}> | tipo `{config.log_type}`" for config in configs]


def _build_log_options(configs: list[AIAnalysisLogChannelConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(f"#{config.channel_id} | {config.log_type}"),
            value=f"{config.channel_id}:{config.log_type}",
            description=f"Canal {config.channel_id}",
        )
        for config in configs[:25]
    ]


def _build_provider_lines(configs: list[AIAnalysisProviderConfig]) -> list[str]:
    return [
        f"`{config.id}` {config.organization}"
        for config in configs
    ]


def _build_provider_options(configs: list[AIAnalysisProviderConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(config.organization),
            value=str(config.id),
            description=f"Provider {config.id}",
        )
        for config in configs[:25]
        if config.id is not None
    ]


def _build_model_lines(configs: list[AIAnalysisModelConfig]) -> list[str]:
    return [
        f"`{config.id}` {config.organization}/{config.model} {'[ativa]' if config.is_enabled else '[inativa]'}"
        for config in configs
    ]


def _build_model_options(configs: list[AIAnalysisModelConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(f"{config.organization} | {config.model}"),
            value=str(config.id),
            description="Ativa" if config.is_enabled else "Inativa",
        )
        for config in configs[:25]
        if config.id is not None
    ]


def _build_action_lines(actions: list[AIAnalysisActionConfig]) -> list[str]:
    return [
        f"`{action.id}` {action.name}/{action.action_type} - {'ativa' if action.is_enabled else 'inativa'}"
        for action in actions
    ]


def _build_action_options(actions: list[AIAnalysisActionConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(f"{action.name} | {action.action_type}"),
            value=str(action.id),
            description=f"Acao {action.id}",
        )
        for action in actions[:25]
        if action.id is not None
    ]


def _build_rule_action_lines(rule_actions: list[AIAnalysisRuleAction]) -> list[str]:
    return [
        (
            f"`{item.rule_action.id}` regra `{item.rule_action.rule_id}` -> "
            f"acao `{item.action.id}` {item.action.name}/{item.action.action_type} "
            f"(ordem {item.rule_action.execution_order})"
        )
        for item in rule_actions
    ]


def _build_rule_action_options(rule_actions: list[AIAnalysisRuleAction]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(
                f"{item.rule_action.rule_id} -> {item.action.name} | ordem {item.rule_action.execution_order}"
            ),
            value=str(item.rule_action.id),
            description=f"Vinculo {item.rule_action.id}",
        )
        for item in rule_actions[:25]
        if item.rule_action.id is not None
    ]


def _build_rule_lines(rules: list[AIAnalysisRuleConfig]) -> list[str]:
    return [
        f"`{rule.id}` {rule.rule_type}/{rule.severity} - {rule.violation_description}"
        for rule in rules
    ]


def _build_rule_options(rules: list[AIAnalysisRuleConfig]) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=_truncate_component_text(f"{rule.rule_type} | {rule.severity}"),
            value=str(rule.id),
            description=f"Regra {rule.id}",
        )
        for rule in rules[:25]
        if rule.id is not None
    ]


def _page_items(items: list, page: int, page_size: int = 25) -> list:
    start = page * page_size
    return items[start : start + page_size]


def _build_rule_summary(
    rules: list[AIAnalysisRuleConfig],
    page: int,
) -> tuple[str, str, int, int]:
    pages_count = max(1, (len(rules) + 24) // 25)
    page = min(page, pages_count - 1)
    lines = _build_rule_lines(_page_items(rules, page))
    name = "Regras atuais"
    if pages_count > 1:
        name = f"Regras atuais (pagina {page + 1}/{pages_count})"
    return (
        name,
        _build_embed_field_value(lines, empty_message="Nenhuma regra configurada."),
        page,
        pages_count,
    )


class SectionSubView(ManagedView):
    parent_view_cls: type[ManagedView]

    async def _go_back(self, interaction: discord.Interaction) -> None:
        view = self.parent_view_cls(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
        )
        view.message = self.message or interaction.message
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, row=4)
    async def back_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._go_back(interaction)


class LogManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.logs"

    async def _replace_with(
        self,
        interaction: discord.Interaction,
        view: ManagedView,
    ) -> None:
        view.message = self.message or interaction.message
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_log_channel_configs(self.guild_id)
        lines = _build_log_lines(configs)
        embed = discord.Embed(
            title="Configurar canais de log",
            description="Escolha a acao que deseja executar para os canais de log.",
            colour=discord.Colour.gold(),
        )
        embed.add_field(
            name="Canais de log atuais",
            value=_build_embed_field_value(lines, empty_message="Nenhum canal de log configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Adicionar log", style=discord.ButtonStyle.success)
    async def add_log_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            LogAddView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Remover log", style=discord.ButtonStyle.danger)
    async def remove_log_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            LogRemoveView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )


class LogSubView(SectionSubView):
    _interaction_scope = "ai_analysis.settings.logs"
    parent_view_cls = LogManagementView


class LogAddView(LogSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_channel_id: int | None = None
        self.selected_log_type: str | None = None
        self.add_item(LogChannelSelect())
        self.add_item(LogTypeSelect())

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_log_channel_configs(self.guild_id)
        lines = _build_log_lines(configs)
        embed = discord.Embed(
            title="Adicionar canal de log",
            description="Selecione um canal do Discord e o tipo de log que ele deve receber.",
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name="Canal selecionado",
            value=f"<#{self.selected_channel_id}>" if self.selected_channel_id else "Nenhum canal selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Tipo selecionado",
            value=f"`{self.selected_log_type}`" if self.selected_log_type else "Nenhum tipo selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Canais de log atuais",
            value=_build_embed_field_value(lines, empty_message="Nenhum canal de log configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Adicionar log", style=discord.ButtonStyle.success, row=2)
    async def add_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_channel_id is None or self.selected_log_type is None:
            await interaction.response.send_message(
                "Selecione um canal e um tipo de log antes de adicionar.",
                ephemeral=True,
            )
            return

        try:
            guild = interaction.guild or self.discord_guild
            channel = _resolve_text_channel(guild, self.selected_channel_id)
            ensure_ai_analysis_guild_baseline(guild)
            ensure_channel_can_receive_logs(channel)
            config = await self.service.upsert_log_channel_config(
                guild_id=self.guild_id,
                channel_id=self.selected_channel_id,
                log_type=self.selected_log_type,
            )
        except DiscordPermissionError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        await self.settings_view.refresh_message()
        if not await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        ):
            return
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Canal de log <#{config.channel_id}> configurado para `{config.log_type}`.",
            ephemeral=True,
        )


class LogRemoveView(LogSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_existing_channel_id: int | None = None
        self.selected_existing_log_type: str | None = None
        self.existing_log_select: ExistingLogConfigSelect | None = None
        self._hydrate_existing_log_select([])

    def _hydrate_existing_log_select(self, configs: list[AIAnalysisLogChannelConfig]) -> None:
        if self.existing_log_select is not None:
            self.remove_item(self.existing_log_select)
            self.existing_log_select = None

        if not configs:
            return

        self.existing_log_select = ExistingLogConfigSelect(_build_log_options(configs))
        self.add_item(self.existing_log_select)

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_log_channel_configs(self.guild_id)
        self._hydrate_existing_log_select(configs)
        lines = _build_log_lines(configs)
        selected = (
            f"<#{self.selected_existing_channel_id}> | `{self.selected_existing_log_type}`"
            if self.selected_existing_channel_id and self.selected_existing_log_type
            else "Nenhuma configuracao de log selecionada."
        )
        embed = discord.Embed(
            title="Remover canal de log",
            description="Selecione uma configuracao ativa para remover.",
            colour=discord.Colour.red(),
        )
        embed.add_field(name="Selecionado", value=selected, inline=False)
        embed.add_field(
            name="Canais de log atuais",
            value=_build_embed_field_value(lines, empty_message="Nenhum canal de log configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Remover log", style=discord.ButtonStyle.danger, row=1)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None or self.selected_existing_log_type is None:
            await interaction.response.send_message(
                "Selecione uma configuracao de log existente antes de remover.",
                ephemeral=True,
            )
            return

        await self.service.remove_log_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
            self.selected_existing_log_type,
        )
        self.selected_existing_channel_id = None
        self.selected_existing_log_type = None
        await self.settings_view.refresh_message()
        if not await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        ):
            return
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            "Configuracao de log removida.",
            ephemeral=True,
        )


class ProviderModelManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.providers"

    async def _replace_with(
        self,
        interaction: discord.Interaction,
        view: ManagedView,
    ) -> None:
        view.message = self.message or interaction.message
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        providers = await self.service.list_provider_configs(self.guild_id)
        models = await self.service.list_model_configs(self.guild_id)
        embed = discord.Embed(
            title="Configurar providers e modelos de IA",
            description="Cadastre providers com chave de API e depois cadastre os modelos desses providers.",
            colour=discord.Colour.teal(),
        )
        embed.add_field(
            name="Providers atuais",
            value=_build_embed_field_value(_build_provider_lines(providers), empty_message="Nenhum provider configurado."),
            inline=False,
        )
        embed.add_field(
            name="Modelos atuais",
            value=_build_embed_field_value(_build_model_lines(models), empty_message="Nenhum modelo configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar provider", style=discord.ButtonStyle.success)
    async def create_provider_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ProviderCreateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Cadastrar modelo", style=discord.ButtonStyle.success)
    async def create_model_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ModelCreateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Atualizar provider", style=discord.ButtonStyle.primary, row=1)
    async def update_provider_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ProviderUpdateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Atualizar modelo", style=discord.ButtonStyle.primary, row=1)
    async def update_model_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ModelUpdateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )


class ProviderModelSubView(SectionSubView):
    _interaction_scope = "ai_analysis.settings.providers"
    parent_view_cls = ProviderModelManagementView


class ProviderCreateView(ProviderModelSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )

    async def build_embed(self) -> discord.Embed:
        providers = await self.service.list_provider_configs(self.guild_id)
        embed = discord.Embed(
            title="Cadastrar provider de IA",
            description="Abra o formulario para selecionar o provider e salvar a chave de API.",
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name="Providers atuais",
            value=_build_embed_field_value(_build_provider_lines(providers), empty_message="Nenhum provider configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar provider", style=discord.ButtonStyle.success, row=1)
    async def create_provider_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(
            ProviderCreateModal(
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                panel_view=self,
            )
        )


class ModelCreateView(ProviderModelSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )

    async def build_embed(self) -> discord.Embed:
        providers = await self.service.list_provider_configs(self.guild_id)
        models = await self.service.list_model_configs(self.guild_id)
        embed = discord.Embed(
            title="Cadastrar modelo de IA",
            description="Cadastre um modelo em um provider ja configurado. O novo modelo sera marcado como ativo.",
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name="Providers atuais",
            value=_build_embed_field_value(_build_provider_lines(providers), empty_message="Nenhum provider configurado."),
            inline=False,
        )
        embed.add_field(
            name="Modelos atuais",
            value=_build_embed_field_value(_build_model_lines(models), empty_message="Nenhum modelo configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar modelo", style=discord.ButtonStyle.success, row=1)
    async def create_model_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        providers = await self.service.list_provider_configs(self.guild_id)
        if not providers:
            await interaction.response.send_message(
                "Cadastre um provider antes de cadastrar modelos.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            ModelCreateModal(
                providers=providers,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                panel_view=self,
            )
        )


class ProviderActionView(ProviderModelSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_provider_id: int | None = None
        self.existing_provider_select: ExistingProviderSelect | None = None
        self._hydrate_existing_provider_select([])

    def _hydrate_existing_provider_select(self, configs: list[AIAnalysisProviderConfig]) -> None:
        if self.existing_provider_select is not None:
            self.remove_item(self.existing_provider_select)
            self.existing_provider_select = None

        if not configs:
            return

        self.existing_provider_select = ExistingProviderSelect(_build_provider_options(configs))
        self.add_item(self.existing_provider_select)

    async def _selected_provider(self) -> AIAnalysisProviderConfig | None:
        if self.selected_provider_id is None:
            return None
        return await self.service.get_provider_config_by_id(self.guild_id, self.selected_provider_id)


class ProviderUpdateView(ProviderActionView):
    async def build_embed(self) -> discord.Embed:
        providers = await self.service.list_provider_configs(self.guild_id)
        self._hydrate_existing_provider_select(providers)
        selected = await self._selected_provider()
        selected_value = (
            f"`{selected.id}` {selected.organization}"
            if selected is not None
            else "Nenhum provider selecionado."
        )
        embed = discord.Embed(
            title="Atualizar provider de IA",
            description="Selecione um provider existente para atualizar a chave de API.",
            colour=discord.Colour.teal(),
        )
        embed.add_field(name="Selecionado", value=selected_value, inline=False)
        embed.add_field(
            name="Providers atuais",
            value=_build_embed_field_value(_build_provider_lines(providers), empty_message="Nenhum provider configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Editar chave", style=discord.ButtonStyle.primary, row=1)
    async def edit_provider_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_provider()
        if existing is None:
            await interaction.response.send_message(
                "Selecione um provider existente antes de editar.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            ProviderConfigModal(
                provider=existing,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                panel_view=self,
            )
        )


class ModelActionView(ProviderModelSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_model_id: int | None = None
        self.existing_model_select: ExistingModelSelect | None = None
        self._hydrate_existing_model_select([])

    def _hydrate_existing_model_select(self, configs: list[AIAnalysisModelConfig]) -> None:
        if self.existing_model_select is not None:
            self.remove_item(self.existing_model_select)
            self.existing_model_select = None

        if not configs:
            return

        self.existing_model_select = ExistingModelSelect(_build_model_options(configs))
        self.add_item(self.existing_model_select)

    async def _selected_model(self) -> AIAnalysisModelConfig | None:
        if self.selected_model_id is None:
            return None
        return await self.service.get_model_config_by_id(self.guild_id, self.selected_model_id)


class ModelUpdateView(ModelActionView):
    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_model_configs(self.guild_id)
        self._hydrate_existing_model_select(configs)
        lines = _build_model_lines(configs)
        selected = await self._selected_model()
        selected_value = (
            f"`{selected.id}` {selected.organization}/{selected.model} "
            f"{'[ativa]' if selected.is_enabled else '[inativa]'}"
            if selected is not None
            else "Nenhum modelo selecionado."
        )
        if selected is not None:
            self.toggle_model_button.label = "Desativar" if selected.is_enabled else "Ativar"
            self.toggle_model_button.style = (
                discord.ButtonStyle.danger if selected.is_enabled else discord.ButtonStyle.success
            )
        else:
            self.toggle_model_button.label = "Ativar/Desativar"
            self.toggle_model_button.style = discord.ButtonStyle.secondary

        embed = discord.Embed(
            title="Atualizar modelo de IA",
            description="Selecione um modelo existente para editar dados ou alterar o status.",
            colour=discord.Colour.teal(),
        )
        embed.add_field(name="Selecionada", value=selected_value, inline=False)
        embed.add_field(
            name="Modelos atuais",
            value=_build_embed_field_value(lines, empty_message="Nenhum modelo configurado."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Editar modelo", style=discord.ButtonStyle.primary, row=1)
    async def edit_model_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_model()
        if existing is None:
            await interaction.response.send_message(
                "Selecione um modelo existente antes de editar.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            ModelConfigModal(
                provider=existing.organization,
                model_id=existing.id,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                existing=existing,
                panel_view=self,
            )
        )

    @discord.ui.button(label="Ativar/Desativar", style=discord.ButtonStyle.secondary, row=1)
    async def toggle_model_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_model()
        if existing is None:
            await interaction.response.send_message(
                "Selecione um modelo existente antes de alterar o status.",
                ephemeral=True,
            )
            return

        guard, updated = await self.service.set_model_enabled_checked(
            self.guild_id,
            existing.id,
            is_enabled=not existing.is_enabled,
        )
        if not guard.allowed:
            await interaction.response.send_message(guard.message, ephemeral=True)
            return
        if updated is None:
            await interaction.response.send_message(
                "Nao foi possivel atualizar o modelo selecionado.",
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        if not await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        ):
            return
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Modelo `{updated.organization}/{updated.model}` agora esta {'ativo' if updated.is_enabled else 'inativo'}.",
            ephemeral=True,
        )


class ActionManagementView(SectionSubView):
    _interaction_scope = "ai_analysis.settings.actions"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )

    async def _replace_with(
        self,
        interaction: discord.Interaction,
        view: ManagedView,
    ) -> None:
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        actions = await self.service.list_actions(self.guild_id)
        embed = discord.Embed(
            title="Configurar acoes de regras",
            description="Crie, atualize ou remova acoes reutilizaveis para vincular nas regras.",
            colour=discord.Colour.blurple(),
        )
        embed.add_field(
            name="Acoes atuais",
            value=_build_embed_field_value(
                _build_action_lines(actions),
                empty_message="Nenhuma acao configurada.",
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Criar acao", style=discord.ButtonStyle.success)
    async def create_action_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ActionCreateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Atualizar acao", style=discord.ButtonStyle.primary)
    async def update_action_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ActionUpdateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Remover acao", style=discord.ButtonStyle.danger)
    async def remove_action_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ActionRemoveView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )


class ActionSubView(SectionSubView):
    _interaction_scope = "ai_analysis.settings.actions"
    parent_view_cls = ActionManagementView


class ActionTypeSelect(discord.ui.Select["ActionTypeSelectionView"]):
    def __init__(self, selected_action_type: str | None = None) -> None:
        super().__init__(
            placeholder="Selecione o tipo da acao",
            options=[
                discord.SelectOption(
                    label=choice.name,
                    value=choice.value,
                    default=choice.value == selected_action_type,
                )
                for choice in ACTION_CHOICES
            ],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_action_type = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ActionTypeSelectionView(ActionSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
        action_id: int | None = None,
        existing_action: AIAnalysisActionConfig | None = None,
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.action_id = action_id
        self.existing_action = existing_action
        self.selected_action_type = (
            existing_action.action_type if existing_action is not None else None
        )
        self.add_item(ActionTypeSelect(self.selected_action_type))

    async def build_embed(self) -> discord.Embed:
        selected = self.selected_action_type or "Nenhum tipo selecionado."
        description = (
            "Selecione o tipo da acao para abrir um formulario com campos especificos."
        )
        if self.existing_action is not None:
            description = (
                f"Atualizando `{self.existing_action.name}`. "
                "Selecione o tipo da acao para abrir o formulario especifico."
            )
        embed = discord.Embed(
            title="Selecionar tipo da acao",
            description=description,
            colour=discord.Colour.green(),
        )
        embed.add_field(name="Tipo selecionado", value=f"`{selected}`", inline=False)
        if self.selected_action_type == "notification":
            embed.add_field(
                name="Exemplo de template",
                value="`{user_mention}, sua mensagem violou: {rule_description}`",
                inline=False,
            )
            embed.add_field(
                name="Tags disponiveis",
                value=", ".join(f"`{{{tag}}}`" for tag in NOTIFICATION_TEMPLATE_TAGS),
                inline=False,
            )
        return embed

    @discord.ui.button(label="Continuar", style=discord.ButtonStyle.success, row=1)
    async def continue_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_action_type is None:
            await interaction.response.send_message(
                "Selecione o tipo da acao antes de continuar.",
                ephemeral=True,
            )
            return

        modal_cls = ACTION_CONFIG_MODAL_BY_TYPE[self.selected_action_type]
        await interaction.response.send_modal(
            modal_cls(
                action_id=self.action_id,
                existing_action=self.existing_action,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                panel_view=self,
            )
        )


class ActionCreateView(ActionSubView):
    async def build_embed(self) -> discord.Embed:
        actions = await self.service.list_actions(self.guild_id)
        embed = discord.Embed(
            title="Criar acao de regra",
            description="Selecione o tipo da acao para abrir o formulario especifico.",
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name="Acoes atuais",
            value=_build_embed_field_value(
                _build_action_lines(actions),
                empty_message="Nenhuma acao configurada.",
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Selecionar tipo", style=discord.ButtonStyle.success)
    async def create_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = ActionTypeSelectionView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self.settings_view,
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )


class ActionActionView(ActionSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_action_id: int | None = None
        self.existing_action_select: ExistingActionSelect | None = None
        self._hydrate_existing_action_select([])

    def _hydrate_existing_action_select(self, actions: list[AIAnalysisActionConfig]) -> None:
        if self.existing_action_select is not None:
            self.remove_item(self.existing_action_select)
            self.existing_action_select = None
        if not actions:
            return
        self.existing_action_select = ExistingActionSelect(_build_action_options(actions))
        self.add_item(self.existing_action_select)

    async def _selected_action(self) -> AIAnalysisActionConfig | None:
        if self.selected_action_id is None:
            return None
        action = await self.service.get_action(self.selected_action_id)
        if action is None or action.guild_id != self.guild_id:
            return None
        return action

    async def _build_action_embed(
        self,
        *,
        title: str,
        description: str,
        colour: discord.Colour,
    ) -> discord.Embed:
        actions = await self.service.list_actions(self.guild_id)
        self._hydrate_existing_action_select(actions)
        selected = await self._selected_action()
        selected_value = (
            f"`{selected.id}` {selected.name}/{selected.action_type}"
            if selected is not None
            else "Nenhuma acao selecionada."
        )
        embed = discord.Embed(title=title, description=description, colour=colour)
        embed.add_field(
            name="Selecionada",
            value=selected_value,
            inline=False,
        )
        embed.add_field(
            name="Acoes atuais",
            value=_build_embed_field_value(
                _build_action_lines(actions),
                empty_message="Nenhuma acao configurada.",
            ),
            inline=False,
        )
        return embed


class ActionUpdateView(ActionActionView):
    async def build_embed(self) -> discord.Embed:
        return await self._build_action_embed(
            title="Atualizar acao de regra",
            description="Selecione uma acao existente e escolha o tipo para editar.",
            colour=discord.Colour.blurple(),
        )

    @discord.ui.button(label="Selecionar tipo", style=discord.ButtonStyle.primary, row=1)
    async def open_form_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_action()
        if existing is None:
            await interaction.response.send_message(
                "Selecione uma acao existente antes de atualizar.",
                ephemeral=True,
            )
            return
        view = ActionTypeSelectionView(
            action_id=existing.id,
            existing_action=existing,
            guild_id=self.guild_id,
            service=self.service,
            settings_view=self.settings_view,
            author_id=self.author_id,
        )
        view.message = self.message or interaction.message
        view.discord_guild = interaction.guild
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )


class ActionRemoveView(ActionActionView):
    async def build_embed(self) -> discord.Embed:
        return await self._build_action_embed(
            title="Remover acao de regra",
            description="Selecione uma acao para remover.",
            colour=discord.Colour.red(),
        )

    @discord.ui.button(label="Remover acao", style=discord.ButtonStyle.danger, row=1)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_action()
        if existing is None:
            await interaction.response.send_message(
                "Selecione uma acao existente antes de remover.",
                ephemeral=True,
            )
            return
        try:
            await self.service.remove_action(existing.id or 0)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        self.selected_action_id = None
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            "Acao removida com sucesso.",
            ephemeral=True,
        )


class RuleManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.rules"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.rule_page = 0
        self.rule_pages_count = 1

    async def _replace_with(
        self,
        interaction: discord.Interaction,
        view: ManagedView,
    ) -> None:
        view.message = self.message or interaction.message
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            view,
            embed=await view.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        rules = await self.service.list_rules(self.guild_id)
        field_name, field_value, self.rule_page, self.rule_pages_count = _build_rule_summary(
            rules,
            self.rule_page,
        )
        self.previous_rule_page_button.disabled = self.rule_page <= 0
        self.next_rule_page_button.disabled = self.rule_page >= self.rule_pages_count - 1
        embed = discord.Embed(
            title="Configurar regras de analise",
            description="Escolha a acao que deseja executar para as regras de analise.",
            colour=discord.Colour.red(),
        )
        embed.add_field(
            name=field_name,
            value=field_value,
            inline=False,
        )
        return embed

    @discord.ui.button(label="Criar regra", style=discord.ButtonStyle.success)
    async def create_rule_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            RuleCreateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Atualizar regra", style=discord.ButtonStyle.primary)
    async def update_rule_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            RuleUpdateView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Remover regra", style=discord.ButtonStyle.danger)
    async def remove_rule_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            RuleRemoveView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Configurar acoes", style=discord.ButtonStyle.secondary, row=1)
    async def action_config_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            ActionManagementView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Vinculos regra-acao", style=discord.ButtonStyle.secondary, row=1)
    async def rule_action_links_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._replace_with(
            interaction,
            RuleActionLinkRemoveView(
                author_id=self.author_id,
                service=self.service,
                guild_id=self.guild_id,
                settings_view=self.settings_view,
            ),
        )

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=1)
    async def previous_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page = max(0, self.rule_page - 1)
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.secondary, row=1)
    async def next_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page += 1
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )


ActionManagementView.parent_view_cls = RuleManagementView


class RuleSubView(SectionSubView):
    _interaction_scope = "ai_analysis.settings.rules"
    parent_view_cls = RuleManagementView


class RuleCreateView(RuleSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.rule_page = 0
        self.rule_pages_count = 1

    async def build_embed(self) -> discord.Embed:
        rules = await self.service.list_rules(self.guild_id)
        actions = await self.service.list_actions(self.guild_id)
        field_name, field_value, self.rule_page, self.rule_pages_count = _build_rule_summary(
            rules,
            self.rule_page,
        )
        self.previous_rule_page_button.disabled = self.rule_page <= 0
        self.next_rule_page_button.disabled = self.rule_page >= self.rule_pages_count - 1
        self.create_button.disabled = not actions
        embed = discord.Embed(
            title="Criar regra de analise",
            description="Abra o formulario para definir tipo, acoes, severidade e descricao.",
            colour=discord.Colour.green(),
        )
        embed.add_field(
            name=field_name,
            value=field_value,
            inline=False,
        )
        embed.add_field(
            name="Acoes disponiveis",
            value=_build_embed_field_value(
                _build_action_lines(actions),
                empty_message="Crie ao menos uma acao antes de criar regras.",
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Abrir formulario", style=discord.ButtonStyle.success)
    async def create_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        actions = await self.service.list_actions(self.guild_id)
        if not actions:
            await interaction.response.send_message(
                "Crie ao menos uma acao antes de criar uma regra.",
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(
            RuleConfigModal(
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                actions=actions,
                panel_view=self,
            )
        )

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=1)
    async def previous_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page = max(0, self.rule_page - 1)
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.secondary, row=1)
    async def next_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page += 1
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )


class RuleActionView(RuleSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_rule_id: int | None = None
        self.rule_page = 0
        self.rule_pages_count = 1
        self.existing_rule_select: ExistingRuleSelect | None = None
        self._hydrate_existing_rule_select([])

    def _hydrate_existing_rule_select(self, rules: list[AIAnalysisRuleConfig]) -> None:
        if self.existing_rule_select is not None:
            self.remove_item(self.existing_rule_select)
            self.existing_rule_select = None

        if not rules:
            self.rule_page = 0
            self.rule_pages_count = 1
            self.previous_rule_page_button.disabled = True
            self.next_rule_page_button.disabled = True
            return

        self.rule_pages_count = max(1, (len(rules) + 24) // 25)
        self.rule_page = min(self.rule_page, self.rule_pages_count - 1)
        self.previous_rule_page_button.disabled = self.rule_page <= 0
        self.next_rule_page_button.disabled = self.rule_page >= self.rule_pages_count - 1
        self.existing_rule_select = ExistingRuleSelect(_build_rule_options(_page_items(rules, self.rule_page)))
        self.add_item(self.existing_rule_select)

    async def select_rule(self, interaction: discord.Interaction, rule_id: int) -> None:
        self.selected_rule_id = rule_id
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    async def _selected_rule(self) -> AIAnalysisRuleConfig | None:
        if self.selected_rule_id is None:
            return None
        rule = await self.service.get_rule(self.selected_rule_id)
        if rule is None or rule.guild_id != self.guild_id:
            return None
        return rule

    async def _build_rule_action_embed(
        self,
        *,
        title: str,
        description: str,
        colour: discord.Colour,
    ) -> discord.Embed:
        rules = await self.service.list_rules(self.guild_id)
        self._hydrate_existing_rule_select(rules)
        field_name, field_value, self.rule_page, self.rule_pages_count = _build_rule_summary(
            rules,
            self.rule_page,
        )
        selected = await self._selected_rule()
        selected_value = (
            f"`{selected.id}` {selected.rule_type}/{selected.severity}\n"
            f"{selected.violation_description}"
            if selected is not None
            else "Nenhuma regra selecionada."
        )
        embed = discord.Embed(title=title, description=description, colour=colour)
        embed.add_field(
            name="Selecionada",
            value=_build_embed_field_value([selected_value], empty_message="Nenhuma regra selecionada."),
            inline=False,
        )
        embed.add_field(
            name=field_name,
            value=field_value,
            inline=False,
        )
        return embed

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=2)
    async def previous_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page = max(0, self.rule_page - 1)
        self.selected_rule_id = None
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.secondary, row=2)
    async def next_rule_page_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.rule_page += 1
        self.selected_rule_id = None
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )


class RuleUpdateView(RuleActionView):
    async def select_rule(self, interaction: discord.Interaction, rule_id: int) -> None:
        rule = await self.service.get_rule(rule_id)
        if rule is None or rule.guild_id != self.guild_id:
            await interaction.response.send_message(
                "A regra selecionada nao esta mais configurada neste servidor.",
                ephemeral=True,
            )
            return

        self.selected_rule_id = rule.id
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    async def build_embed(self) -> discord.Embed:
        return await self._build_rule_action_embed(
            title="Atualizar regra de analise",
            description="Selecione uma regra existente e abra o formulario para editar os campos.",
            colour=discord.Colour.blurple(),
        )

    @discord.ui.button(label="Abrir formulario", style=discord.ButtonStyle.primary, row=1)
    async def open_form_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        existing = await self._selected_rule()
        if existing is None:
            await interaction.response.send_message(
                "Selecione uma regra existente antes de atualizar.",
                ephemeral=True,
            )
            return
        actions = await self.service.list_actions(self.guild_id)
        if not actions:
            await interaction.response.send_message(
                "Crie ao menos uma acao antes de atualizar uma regra.",
                ephemeral=True,
            )
            return
        selected_links = await self.service.list_rule_actions(
            self.guild_id,
            existing.id,
            include_disabled=True,
        )

        await interaction.response.send_modal(
            RuleConfigModal(
                rule_id=existing.id,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                selected_rule_type=existing.rule_type,
                selected_severity=existing.severity,
                existing_description=existing.violation_description,
                actions=actions,
                selected_action_ids=[item.action.id for item in selected_links if item.action.id is not None],
                panel_view=self,
            )
        )


class RuleRemoveView(RuleActionView):
    async def build_embed(self) -> discord.Embed:
        return await self._build_rule_action_embed(
            title="Remover regra de analise",
            description="Selecione uma regra ativa para remover.",
            colour=discord.Colour.red(),
        )

    @discord.ui.button(label="Remover regra", style=discord.ButtonStyle.danger, row=1)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_rule_id is None:
            await interaction.response.send_message(
                "Selecione uma regra existente antes de remover.",
                ephemeral=True,
            )
            return

        guard = await self.service.remove_rule_checked(self.guild_id, self.selected_rule_id)
        if not guard.allowed:
            await interaction.response.send_message(guard.message, ephemeral=True)
            return

        self.selected_rule_id = None
        await self.settings_view.refresh_message()
        if not await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        ):
            return
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            "Regra removida com sucesso.",
            ephemeral=True,
        )


class RuleActionLinkRemoveView(RuleSubView):
    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_rule_action_id: int | None = None
        self.existing_rule_action_select: ExistingRuleActionSelect | None = None
        self._hydrate_existing_rule_action_select([])

    def _hydrate_existing_rule_action_select(self, rule_actions: list[AIAnalysisRuleAction]) -> None:
        if self.existing_rule_action_select is not None:
            self.remove_item(self.existing_rule_action_select)
            self.existing_rule_action_select = None
        if not rule_actions:
            return
        self.existing_rule_action_select = ExistingRuleActionSelect(_build_rule_action_options(rule_actions))
        self.add_item(self.existing_rule_action_select)

    async def build_embed(self) -> discord.Embed:
        rule_actions = await self.service.list_rule_actions(
            self.guild_id,
            include_disabled=True,
        )
        self._hydrate_existing_rule_action_select(rule_actions)
        selected_value = (
            f"Vinculo `{self.selected_rule_action_id}` selecionado."
            if self.selected_rule_action_id is not None
            else "Nenhum vinculo selecionado."
        )
        embed = discord.Embed(
            title="Vinculos regra-acao",
            description="Visualize ou remova vinculos entre regras e acoes.",
            colour=discord.Colour.blurple(),
        )
        embed.add_field(name="Selecionado", value=selected_value, inline=False)
        embed.add_field(
            name="Vinculos atuais",
            value=_build_embed_field_value(
                _build_rule_action_lines(rule_actions),
                empty_message="Nenhum vinculo configurado.",
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Remover vinculo", style=discord.ButtonStyle.danger, row=1)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_rule_action_id is None:
            await interaction.response.send_message(
                "Selecione um vinculo antes de remover.",
                ephemeral=True,
            )
            return
        try:
            await self.service.unlink_rule_action(self.guild_id, self.selected_rule_action_id)
        except (LookupError, ValueError) as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        self.selected_rule_action_id = None
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            "Vinculo removido com sucesso.",
            ephemeral=True,
        )


class AIAnalysisSettingsView(discord.ui.View):
    _interaction_scope = "ai_analysis.settings"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.service = service
        self.guild_id = guild_id
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Apenas quem executou o comando pode usar este painel.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True

        if self.message is not None:
            await self.message.edit(view=self)

    async def refresh_message(self) -> None:
        if self.message is None:
            return
        await self.message.edit(embed=await self._build_embed(), view=self)

    async def _sync_toggle_button(self) -> None:
        status = await self.service.get_setup_status(self.guild_id)
        if not status.guild_enabled:
            self.toggle_service_button.label = "Guild inativa"
            self.toggle_service_button.style = discord.ButtonStyle.secondary
            self.toggle_service_button.disabled = True
            return

        if status.ai_analysis_enabled:
            self.toggle_service_button.disabled = False
            self.toggle_service_button.label = "Desativar servico"
            self.toggle_service_button.style = discord.ButtonStyle.danger
        elif status.completed_required_steps < status.total_required_steps:
            self.toggle_service_button.disabled = True
            self.toggle_service_button.label = "Checklist pendente"
            self.toggle_service_button.style = discord.ButtonStyle.secondary
        else:
            self.toggle_service_button.disabled = False
            self.toggle_service_button.label = "Ativar servico"
            self.toggle_service_button.style = discord.ButtonStyle.success

    async def _build_snapshot(self) -> AIAnalysisSettingsSnapshot:
        return await self.service.get_settings_snapshot(self.guild_id)

    async def _build_embed(self) -> discord.Embed:
        snapshot = await self._build_snapshot()
        await self._sync_toggle_button()
        colour = discord.Colour.green() if snapshot.status_label == "Pronto" else discord.Colour.orange()
        embed = discord.Embed(
            title="Configuracao de analise por IA",
            description=snapshot.setup_summary,
            colour=colour,
        )
        embed.add_field(name="Servidor", value=snapshot.guild_name, inline=False)
        embed.add_field(name="Guild", value=snapshot.guild_status_label, inline=True)
        embed.add_field(name="Servico", value=snapshot.service_status_label, inline=True)
        embed.add_field(
            name="Status",
            value=f"{snapshot.status_label} ({snapshot.progress_label})",
            inline=False,
        )
        embed.add_field(
            name="Checklist obrigatorio",
            value=_build_embed_field_value(snapshot.checklist_lines, empty_message="Nenhuma pendencia obrigatoria."),
            inline=False,
        )
        embed.add_field(
            name="Canais monitorados",
            value=_build_embed_field_value(snapshot.watched_channels, empty_message="Nenhum canal monitorado."),
            inline=False,
        )
        embed.add_field(
            name="Modelos",
            value=_build_embed_field_value(snapshot.models, empty_message="Nenhum modelo configurado."),
            inline=False,
        )
        embed.add_field(
            name="Regras",
            value=_build_embed_field_value(snapshot.rules, empty_message="Nenhuma regra configurada."),
            inline=False,
        )
        embed.add_field(
            name="Canais de log",
            value=_build_embed_field_value(snapshot.log_channels, empty_message="Nenhum canal de log configurado."),
            inline=False,
        )
        embed.add_field(
            name="Proximos passos",
            value=_build_embed_field_value(snapshot.next_steps, empty_message="Nenhuma pendencia obrigatoria."),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Atualizar status", style=discord.ButtonStyle.primary, row=0)
    async def refresh_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self._build_embed(),
        )

    @discord.ui.button(label="Alternar servico", style=discord.ButtonStyle.secondary, row=0)
    async def toggle_service_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        status = await self.service.get_setup_status(self.guild_id)
        if not status.guild_enabled:
            await interaction.response.send_message(
                "A guild esta inativa no sistema. O servico de analise por IA permanece desativado.",
                ephemeral=True,
            )
            return
        if (
            not status.ai_analysis_enabled
            and status.completed_required_steps < status.total_required_steps
        ):
            missing_steps = _build_missing_required_setup_steps(status)
            await interaction.response.send_message(
                (
                    "Conclua o checklist obrigatorio antes de ativar o servico de analise por IA.\n"
                    f"Pendencias: {'; '.join(missing_steps)}."
                ),
                ephemeral=True,
            )
            return

        try:
            updated = await self.service.set_service_enabled(
                self.guild_id,
                is_enabled=not status.ai_analysis_enabled,
            )
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        action = "ativado" if updated.ai_analysis_enabled else "desativado"
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self._build_embed(),
        )
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Servico de analise por IA {action} para este servidor.",
            ephemeral=True,
        )

    @discord.ui.button(label="Configurar canais", style=discord.ButtonStyle.secondary, row=1)
    async def channel_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = ChannelManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar logs", style=discord.ButtonStyle.secondary, row=1)
    async def log_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = LogManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar IA", style=discord.ButtonStyle.secondary, row=2)
    async def provider_model_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = ProviderModelManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar regra", style=discord.ButtonStyle.secondary, row=2)
    async def rule_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = RuleManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    async def send(self, interaction: discord.Interaction) -> None:
        message = await interaction.followup.send(
            embed=await self._build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        self.message = message
