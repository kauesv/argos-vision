import logging

import discord
from discord import app_commands


class BaseAdminGroup(app_commands.Group):
    def __init__(self, *, name: str, description: str, log_scope: str) -> None:
        super().__init__(name=name, description=description)
        self._log_scope = log_scope

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild_id is None or permissions is None or not permissions.administrator:
            await self._safe_send_message(
                interaction,
                "Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    def _log_interaction_failure(
        self,
        interaction: discord.Interaction,
        *,
        action: str,
        exc: Exception,
    ) -> None:
        logging.warning(
            "Falha de interacao em %s: action=%s command=%s guild_id=%s channel_id=%s user_id=%s error=%s",
            self._log_scope,
            action,
            getattr(interaction.command, "qualified_name", "unknown"),
            interaction.guild_id,
            interaction.channel_id,
            interaction.user.id,
            exc,
        )

    async def _safe_send_message(
        self,
        interaction: discord.Interaction,
        content: str,
        *,
        ephemeral: bool,
    ) -> bool:
        try:
            await interaction.response.send_message(content, ephemeral=ephemeral)
            return True
        except (discord.NotFound, discord.HTTPException) as exc:
            self._log_interaction_failure(interaction, action="send_message", exc=exc)
            return False

    async def _safe_defer(
        self,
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
            self._log_interaction_failure(interaction, action="defer", exc=exc)
            return False

    async def _defer_ephemeral(self, interaction: discord.Interaction) -> bool:
        return await self._safe_defer(interaction, ephemeral=True)
