import discord
from discord import app_commands
from discord.ext import commands

from bot_discord.features.guild_settings.presentation.discord.views.panel import (
    GuildSettingsView,
)
from bot_discord.features.guild_settings.application.services import GuildSettingsService
from bot_discord.integrations.discord.ui.interaction import safe_defer, safe_send_message


GUILD_SETTINGS_SCOPE = "guild_settings"


def build_settings_command(
    service: GuildSettingsService,
) -> app_commands.Command:
    @app_commands.command(
        name="settings",
        description="Exibe o painel global de configurações.",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    async def settings(interaction: discord.Interaction) -> None:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if (
            interaction.guild is None
            or interaction.guild_id is None
            or permissions is None
            or not permissions.administrator
        ):
            await safe_send_message(
                GUILD_SETTINGS_SCOPE,
                interaction,
                "Administrator permission required.",
                ephemeral=True,
            )
            return

        if not await safe_defer(GUILD_SETTINGS_SCOPE, interaction, ephemeral=True):
            return
        await service.ensure_discord_guild(interaction.guild)

        view = GuildSettingsView(
            author_id=interaction.user.id,
            service=service,
            guild_id=interaction.guild_id,
        )
        await view.send(interaction)

    return settings


async def setup(bot: commands.Bot) -> None:
    bot.tree.add_command(build_settings_command(GuildSettingsService(bot.dependencies.repository)))
