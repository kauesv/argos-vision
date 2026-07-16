from dataclasses import dataclass

import discord

from bot_discord.services.guild_settings import GuildSettingsService
from bot_discord.views.ai_analysis_settings import AIAnalysisSettingsView
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


@dataclass(frozen=True, slots=True)
class GuildSettingsEmbedSnapshot:
    guild_name: str
    guild_status_label: str
    active_services_summary: str
    services_lines: list[str]


class GuildSettingsView(discord.ui.View):
    def __init__(
        self,
        *,
        author_id: int,
        repository: AiAnalysisRepository,
        guild_id: int,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.repository = repository
        self.guild_id = guild_id
        self.settings_service = GuildSettingsService(repository)
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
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

    async def _sync_buttons(self) -> None:
        snapshot = await self.settings_service.get_snapshot(self.guild_id)
        if snapshot.guild_enabled:
            self.toggle_guild_button.label = "Desativar guild"
            self.toggle_guild_button.style = discord.ButtonStyle.danger
        else:
            self.toggle_guild_button.label = "Ativar guild"
            self.toggle_guild_button.style = discord.ButtonStyle.success

    async def _build_snapshot(self) -> GuildSettingsEmbedSnapshot:
        snapshot = await self.settings_service.get_snapshot(self.guild_id)
        services_lines = [
            (
                f"{service.display_name}: {service.enabled_label} | "
                f"{service.readiness_label} | {service.summary}"
            )
            for service in snapshot.services
        ]
        return GuildSettingsEmbedSnapshot(
            guild_name=snapshot.guild_name,
            guild_status_label="Ativa" if snapshot.guild_enabled else "Inativa",
            active_services_summary=f"{snapshot.active_services_count}/{len(snapshot.services)} servico(s) ativo(s)",
            services_lines=services_lines,
        )

    async def _build_embed(self) -> discord.Embed:
        await self._sync_buttons()
        snapshot = await self._build_snapshot()
        colour = discord.Colour.green() if snapshot.guild_status_label == "Ativa" else discord.Colour.red()
        embed = discord.Embed(
            title="Configuracao global do servidor",
            description=snapshot.active_services_summary,
            colour=colour,
        )
        embed.add_field(name="Servidor", value=snapshot.guild_name, inline=False)
        embed.add_field(name="Guild", value=snapshot.guild_status_label, inline=False)
        embed.add_field(
            name="Servicos",
            value="\n".join(snapshot.services_lines) if snapshot.services_lines else "Nenhum servico registrado.",
            inline=False,
        )
        embed.add_field(
            name="Painel especializado",
            value="Use o botao `Abrir AI Analysis` para configurar a feature em detalhe.",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Atualizar", style=discord.ButtonStyle.primary)
    async def refresh_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(embed=await self._build_embed(), view=self)

    @discord.ui.button(label="Alternar guild", style=discord.ButtonStyle.secondary)
    async def toggle_guild_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        snapshot = await self.settings_service.get_snapshot(self.guild_id)
        updated = await self.settings_service.set_guild_enabled(
            self.guild_id,
            is_enabled=not snapshot.guild_enabled,
        )
        action = "ativada" if updated.guild_enabled else "desativada"
        await interaction.response.edit_message(embed=await self._build_embed(), view=self)
        await interaction.followup.send(
            f"Guild {action} no sistema. Quando a guild e desativada, o AI Analysis tambem e desligado.",
            ephemeral=True,
        )

    @discord.ui.button(label="Abrir AI Analysis", style=discord.ButtonStyle.secondary)
    async def open_ai_analysis_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

        view = AIAnalysisSettingsView(
            author_id=interaction.user.id,
            repository=self.repository,
            guild_id=self.guild_id,
        )
        await view.send(interaction)

    async def send(self, interaction: discord.Interaction) -> None:
        message = await interaction.followup.send(
            embed=await self._build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        self.message = message
