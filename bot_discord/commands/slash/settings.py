import discord
from discord import app_commands

from bot_discord.services.guild_sync import ensure_guild_exists
from bot_discord.views.guild_settings import GuildSettingsView
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


def build_settings_command(
    repository: AiAnalysisRepository,
) -> app_commands.Command:
    @app_commands.command(
        name="settings",
        description="Exibe o painel global de configuracao deste servidor",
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
            await interaction.response.send_message(
                "Administrator permission required.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        await ensure_guild_exists(repository, interaction.guild)

        view = GuildSettingsView(
            author_id=interaction.user.id,
            repository=repository,
            guild_id=interaction.guild_id,
        )
        await view.send(interaction)

    return settings
