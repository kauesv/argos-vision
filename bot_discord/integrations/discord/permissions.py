from __future__ import annotations

import discord


class DiscordPermissionError(RuntimeError):
    def __init__(
        self,
        *,
        operation: str,
        missing_permissions: list[str] | None = None,
        reason: str | None = None,
    ) -> None:
        self.operation = operation
        self.missing_permissions = missing_permissions or []
        self.reason = reason
        super().__init__(
            format_missing_permissions_message(
                operation=operation,
                missing_permissions=self.missing_permissions,
                reason=reason,
            )
        )


PERMISSION_LABELS: dict[str, str] = {
    "view_channel": "Ver canal",
    "send_messages": "Enviar mensagens",
    "embed_links": "Inserir links",
    "read_message_history": "Ler historico de mensagens",
    "manage_messages": "Gerenciar mensagens",
    "ban_members": "Banir membros",
    "kick_members": "Expulsar membros",
    "moderate_members": "Moderar membros",
    "manage_roles": "Gerenciar cargos",
}

AI_ANALYSIS_BASELINE_GUILD_PERMISSIONS: tuple[str, ...] = (
    "view_channel",
    "read_message_history",
    "send_messages",
    "embed_links",
    "manage_messages",
    "ban_members",
    "kick_members",
    "moderate_members",
    "manage_roles",
)

WATCHED_CHANNEL_PERMISSIONS: tuple[str, ...] = (
    "view_channel",
    "read_message_history",
)

LOG_CHANNEL_PERMISSIONS: tuple[str, ...] = (
    "view_channel",
    "send_messages",
    "embed_links",
)

MESSAGE_DELETE_CHANNEL_PERMISSIONS: tuple[str, ...] = (
    "view_channel",
    "read_message_history",
    "manage_messages",
)

CHANNEL_NOTIFICATION_PERMISSIONS: tuple[str, ...] = (
    "view_channel",
    "send_messages",
)

MODERATION_ACTION_GUILD_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "ban": ("ban_members",),
    "kick": ("kick_members",),
    "mute": ("moderate_members",),
    "add_role": ("manage_roles",),
    "remove_role": ("manage_roles",),
}

ACTION_OPERATION_LABELS: dict[str, str] = {
    "ban": "executar a acao ban",
    "kick": "executar a acao kick",
    "mute": "executar a acao mute",
    "add_role": "executar a acao add_role",
    "remove_role": "executar a acao remove_role",
    "delete_violation_messages": "apagar mensagens da violacao",
    "notification_channel": "enviar notificacao no canal",
}


def _permission_label(permission: str) -> str:
    return PERMISSION_LABELS.get(permission, permission)


def format_permission_list(permissions: list[str]) -> str:
    return ", ".join(_permission_label(permission) for permission in permissions)


def format_missing_permissions_message(
    *,
    operation: str,
    missing_permissions: list[str] | None = None,
    reason: str | None = None,
    target: str | None = None,
) -> str:
    target_suffix = f" em {target}" if target else ""
    if missing_permissions:
        return (
            f"Nao consegui {operation}{target_suffix}. "
            f"Faltam permissoes para o bot: {format_permission_list(missing_permissions)}."
        )
    if reason:
        return f"Nao consegui {operation}{target_suffix}. {reason}"
    return f"Nao consegui {operation}{target_suffix}. Faltam permissoes para o bot."


def _bot_member(guild: discord.Guild | None) -> discord.Member | None:
    if guild is None:
        return None
    return guild.me


def missing_guild_permissions(
    guild: discord.Guild | None,
    required_permissions: tuple[str, ...],
) -> list[str]:
    member = _bot_member(guild)
    if member is None:
        return list(required_permissions)

    permissions = member.guild_permissions
    if permissions.administrator:
        return []
    return [
        permission
        for permission in required_permissions
        if not getattr(permissions, permission, False)
    ]


def missing_channel_permissions(
    channel: discord.abc.GuildChannel | discord.Thread | None,
    required_permissions: tuple[str, ...],
) -> list[str]:
    if channel is None:
        return list(required_permissions)

    member = _bot_member(channel.guild)
    if member is None:
        return list(required_permissions)

    permissions = channel.permissions_for(member)
    if permissions.administrator:
        return []
    return [
        permission
        for permission in required_permissions
        if not getattr(permissions, permission, False)
    ]


def role_hierarchy_error(
    *,
    guild: discord.Guild | None,
    role: discord.Role | None,
) -> str | None:
    member = _bot_member(guild)
    if guild is None or member is None or role is None:
        return "Nao consegui validar a hierarquia do cargo selecionado."
    if role.is_default():
        return "O cargo @everyone nao pode ser usado nesta acao."
    if role >= member.top_role:
        return "O cargo do bot precisa estar acima do cargo selecionado na hierarquia do Discord."
    return None


def ensure_ai_analysis_guild_baseline(guild: discord.Guild | None) -> None:
    missing = missing_guild_permissions(guild, AI_ANALYSIS_BASELINE_GUILD_PERMISSIONS)
    if missing:
        raise DiscordPermissionError(
            operation="usar a analise por IA neste servidor",
            missing_permissions=missing,
        )


def ensure_channel_can_be_monitored(
    channel: discord.TextChannel | discord.Thread | None,
) -> None:
    missing = missing_channel_permissions(channel, WATCHED_CHANNEL_PERMISSIONS)
    if missing:
        raise DiscordPermissionError(
            operation="monitorar este canal",
            missing_permissions=missing,
        )


def ensure_channel_can_receive_logs(
    channel: discord.TextChannel | discord.Thread | None,
) -> None:
    missing = missing_channel_permissions(channel, LOG_CHANNEL_PERMISSIONS)
    if missing:
        raise DiscordPermissionError(
            operation="configurar este canal de log",
            missing_permissions=missing,
        )


def ensure_moderation_action_baseline(
    *,
    guild: discord.Guild | None,
    action_type: str,
    role: discord.Role | None = None,
) -> None:
    operation = ACTION_OPERATION_LABELS.get(action_type, f"executar {action_type}")
    missing = missing_guild_permissions(
        guild,
        MODERATION_ACTION_GUILD_PERMISSIONS.get(action_type, ()),
    )
    if missing:
        raise DiscordPermissionError(
            operation=operation,
            missing_permissions=missing,
        )

    if action_type in {"add_role", "remove_role"}:
        hierarchy_error = role_hierarchy_error(guild=guild, role=role)
        if hierarchy_error:
            raise DiscordPermissionError(
                operation=operation,
                reason=hierarchy_error,
            )


def missing_watched_channel_permissions(
    channel: discord.TextChannel | discord.Thread | None,
) -> list[str]:
    return missing_channel_permissions(channel, WATCHED_CHANNEL_PERMISSIONS)


def required_permissions_for_action(action_type: str, *, delivery: str = "channel") -> tuple[str, ...]:
    if action_type == "delete_violation_messages":
        return MESSAGE_DELETE_CHANNEL_PERMISSIONS
    if action_type == "notification" and delivery == "channel":
        return CHANNEL_NOTIFICATION_PERMISSIONS
    return MODERATION_ACTION_GUILD_PERMISSIONS.get(action_type, ())
