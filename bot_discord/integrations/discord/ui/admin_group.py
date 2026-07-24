import discord
from discord import app_commands

from bot_discord.integrations.discord.ui.interaction import (
    log_interaction_failure,
    safe_defer,
    safe_followup_send,
    safe_send_message,
)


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
        log_interaction_failure(
            self._log_scope,
            interaction,
            action=action,
            exc=exc,
        )

    async def _safe_send_message(
        self,
        interaction: discord.Interaction,
        content: str,
        *,
        ephemeral: bool,
    ) -> bool:
        return await safe_send_message(
            self._log_scope,
            interaction,
            content,
            ephemeral=ephemeral,
        )

    async def _safe_followup_send(
        self,
        interaction: discord.Interaction,
        content: str | None = None,
        **kwargs,
    ) -> bool:
        return await safe_followup_send(
            self._log_scope,
            interaction,
            content,
            **kwargs,
        )

    async def _safe_defer(
        self,
        interaction: discord.Interaction,
        *,
        ephemeral: bool,
        thinking: bool = False,
    ) -> bool:
        return await safe_defer(
            self._log_scope,
            interaction,
            ephemeral=ephemeral,
            thinking=thinking,
        )

    async def _defer_ephemeral(self, interaction: discord.Interaction) -> bool:
        return await self._safe_defer(interaction, ephemeral=True)
