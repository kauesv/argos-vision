from typing import Any

import discord

from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
)
from bot_discord.features.ai_analysis.presentation.discord.views.notification_templates import (
    ModerationActionError,
    format_notification_template_tags,
    validate_notification_template,
)
from bot_discord.integrations.discord.choices import NOTIFICATION_DELIVERY_CHOICES
from bot_discord.integrations.discord.permissions import (
    DiscordPermissionError,
    ensure_ai_analysis_guild_baseline,
    ensure_moderation_action_baseline,
)
from bot_discord.integrations.discord.ui.interaction import (
    safe_defer,
    safe_followup_send,
    safe_send_message,
)
from domain.action_specs import (
    BAN_DELETE_MESSAGE_SECONDS_DEFAULT,
    BAN_DELETE_MESSAGE_SECONDS_MAX,
    BAN_DELETE_MESSAGE_SECONDS_MIN,
    DEFAULT_NOTIFICATION_TEMPLATE,
    MUTE_DURATION_SECONDS_DEFAULT,
    MUTE_DURATION_SECONDS_MAX,
    MUTE_DURATION_SECONDS_MIN,
)
from domain.models import AIAnalysisActionConfig


AI_ANALYSIS_SETTINGS_SCOPE = "ai_analysis.settings"


class BaseActionConfigModal(discord.ui.Modal):
    def __init__(
        self,
        *,
        title: str,
        action_type: str,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: Any,
        author_id: int,
        action_id: int | None = None,
        existing_action: AIAnalysisActionConfig | None = None,
        panel_view: Any | None = None,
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
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        if not await safe_defer(
            AI_ANALYSIS_SETTINGS_SCOPE,
            interaction,
            ephemeral=True,
            thinking=True,
        ):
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
            placeholder=(
                f"{BAN_DELETE_MESSAGE_SECONDS_MIN} a {BAN_DELETE_MESSAGE_SECONDS_MAX}. "
                f"Padrao: {BAN_DELETE_MESSAGE_SECONDS_DEFAULT}"
            ),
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
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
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
            placeholder=(
                f"{MUTE_DURATION_SECONDS_MIN} a {MUTE_DURATION_SECONDS_MAX}. "
                f"Padrao: {MUTE_DURATION_SECONDS_DEFAULT}"
            ),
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
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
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
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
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
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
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
            placeholder=f"Ex.: {DEFAULT_NOTIFICATION_TEMPLATE}",
            default=existing_action.message_template if existing_action is not None else None,
        )
        self.add_item(self.notification_delivery)
        self.add_item(self.message_template)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        message_template = str(self.message_template).strip()
        try:
            validate_notification_template(message_template)
        except ModerationActionError as exc:
            await safe_send_message(
                AI_ANALYSIS_SETTINGS_SCOPE,
                interaction,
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
