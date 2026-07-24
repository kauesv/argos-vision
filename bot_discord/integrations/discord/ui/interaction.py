import logging
from typing import Any

import discord


def log_interaction_failure(
    scope: str,
    interaction: discord.Interaction,
    *,
    action: str,
    exc: Exception,
) -> None:
    logging.warning(
        "Falha de interacao em %s: action=%s command=%s guild_id=%s channel_id=%s user_id=%s error=%s",
        scope,
        action,
        getattr(interaction.command, "qualified_name", "unknown"),
        interaction.guild_id,
        interaction.channel_id,
        interaction.user.id,
        exc,
    )


async def safe_send_message(
    scope: str,
    interaction: discord.Interaction,
    content: str | None = None,
    **kwargs: Any,
) -> bool:
    try:
        if interaction.response.is_done():
            await interaction.followup.send(content, **kwargs)
        else:
            await interaction.response.send_message(content, **kwargs)
        return True
    except (discord.NotFound, discord.HTTPException) as exc:
        log_interaction_failure(scope, interaction, action="send_message", exc=exc)
        return False


async def safe_followup_send(
    scope: str,
    interaction: discord.Interaction,
    content: str | None = None,
    **kwargs: Any,
) -> bool:
    try:
        await interaction.followup.send(content, **kwargs)
        return True
    except (discord.NotFound, discord.HTTPException) as exc:
        log_interaction_failure(scope, interaction, action="followup_send", exc=exc)
        return False


async def safe_followup_send_message(
    scope: str,
    interaction: discord.Interaction,
    content: str | None = None,
    **kwargs: Any,
) -> discord.Message | None:
    try:
        return await interaction.followup.send(content, **kwargs)
    except (discord.NotFound, discord.HTTPException) as exc:
        log_interaction_failure(scope, interaction, action="followup_send", exc=exc)
        return None


async def safe_defer(
    scope: str,
    interaction: discord.Interaction,
    *,
    ephemeral: bool,
    thinking: bool = False,
) -> bool:
    if interaction.response.is_done():
        return True

    try:
        await interaction.response.defer(ephemeral=ephemeral, thinking=thinking)
        return True
    except (discord.NotFound, discord.HTTPException) as exc:
        log_interaction_failure(scope, interaction, action="defer", exc=exc)
        return False


async def safe_edit_message(
    scope: str,
    interaction: discord.Interaction,
    **kwargs: Any,
) -> bool:
    try:
        if interaction.response.is_done():
            await interaction.edit_original_response(**kwargs)
        else:
            await interaction.response.edit_message(**kwargs)
        return True
    except (discord.NotFound, discord.HTTPException) as exc:
        log_interaction_failure(scope, interaction, action="edit_message", exc=exc)
        return False


async def safe_refresh_view(
    scope: str,
    interaction: discord.Interaction,
    view: discord.ui.View,
    **kwargs: Any,
) -> bool:
    kwargs["view"] = view
    return await safe_edit_message(scope, interaction, **kwargs)
