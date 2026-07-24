from __future__ import annotations

import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from bot_discord.features.ai_usage.application.services import (
    AIUsageReportingService,
    LangSmithUsageError,
    LangSmithUsageLimitError,
)
from bot_discord.features.ai_usage.presentation.discord.views.panel import (
    AIUsageReportView,
    build_report_embed,
)
from bot_discord.integrations.discord.choices import AI_PROVIDER_CHOICES
from bot_discord.integrations.discord.ui.admin_group import BaseAdminGroup

PERIOD_TYPE_CHOICES = [
    app_commands.Choice(name="hours", value="hours"),
    app_commands.Choice(name="days", value="days"),
    app_commands.Choice(name="month", value="month"),
]


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class AIUsageAdminGroup(BaseAdminGroup):
    def __init__(
        self,
        service: AIUsageReportingService,
    ) -> None:
        super().__init__(
            name="ai_usage",
            description="Consultar consumo de tokens e custos da IA",
            log_scope="ai_usage",
        )
        self.service = service
        for command_name in (
            "details_channel",
            "details_server",
            "details_model",
        ):
            self.remove_command(command_name)

    @app_commands.command(
        name="panel",
        description="Abrir painel guiado para relatórios de uso da IA.",
    )
    async def panel(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")
        if not await self._defer_ephemeral(interaction):
            return
        await self._ensure_guild(interaction)
        view = AIUsageReportView(
            author_id=interaction.user.id,
            guild_id=interaction.guild_id,
            channel_id=interaction.channel.id if interaction.channel is not None else None,
            usage_service=self.service,
        )
        await view.send(interaction)

    async def _ensure_guild(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")
        await self.service.ensure_discord_guild(interaction.guild)

    async def _send_report(
        self,
        interaction: discord.Interaction,
        *,
        period_type: str,
        value: int,
        year: int | None = None,
        channel_id: int | None,
        provider: str | None = None,
        model: str | None = None,
        ephemeral: bool = False,
        scope_label: str,
    ) -> None:
        if interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")

        if not await self._safe_defer(interaction, thinking=True, ephemeral=ephemeral):
            return
        await self._ensure_guild(interaction)

        try:
            report = await asyncio.to_thread(
                self.service.build_report,
                guild_id=interaction.guild_id,
                period_type=period_type,
                value=value,
                year=year,
                channel_id=channel_id,
                provider=provider,
                model=model,
                scope_label=scope_label,
            )
        except LangSmithUsageLimitError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=ephemeral)
            return
        except LangSmithUsageError as exc:
            await self._safe_followup_send(interaction, 
                str(exc),
                ephemeral=True,
            )
            return

        await self._safe_followup_send(interaction, embed=build_report_embed(report), ephemeral=ephemeral)

    @app_commands.command(
        name="details_channel",
        description="Detalhes do consumo de IA deste canal.",
    )
    @app_commands.choices(period_type=PERIOD_TYPE_CHOICES)
    async def details_channel(
        self,
        interaction: discord.Interaction,
        period_type: app_commands.Choice[str],
        value: app_commands.Range[int, 1, 720],
        year: app_commands.Range[int, 2000, 9999] | None = None,
    ) -> None:
        if interaction.channel is None:
            raise RuntimeError("Channel context is required for this command.")

        await self._send_report(
            interaction,
            period_type=period_type.value,
            value=value,
            year=year,
            channel_id=interaction.channel.id,
            ephemeral=True,
            scope_label=f"canal #{interaction.channel}",
        )

    @app_commands.command(
        name="details_server",
        description="Detalhes do consumo de IA agregado do servidor.",
    )
    @app_commands.choices(period_type=PERIOD_TYPE_CHOICES)
    async def server_report(
        self,
        interaction: discord.Interaction,
        period_type: app_commands.Choice[str],
        value: app_commands.Range[int, 1, 720],
        year: app_commands.Range[int, 2000, 9999] | None = None,
    ) -> None:
        guild_name = interaction.guild.name if interaction.guild is not None else str(interaction.guild_id)
        await self._send_report(
            interaction,
            period_type=period_type.value,
            value=value,
            year=year,
            channel_id=None,
            scope_label=f"servidor {guild_name}",
        )

    @app_commands.command(
        name="details_model",
        description="Detalhes do consumo de IA filtrando por provider e modelo.",
    )
    @app_commands.choices(provider=AI_PROVIDER_CHOICES, period_type=PERIOD_TYPE_CHOICES)
    async def details_model(
        self,
        interaction: discord.Interaction,
        provider: app_commands.Choice[str],
        model: app_commands.Range[str, 1, 120],
        period_type: app_commands.Choice[str],
        value: app_commands.Range[int, 1, 720],
        year: app_commands.Range[int, 2000, 9999] | None = None,
    ) -> None:
        await self._send_report(
            interaction,
            period_type=period_type.value,
            value=value,
            year=year,
            channel_id=None,
            provider=provider.value,
            model=model,
            scope_label=f"provider `{provider.value}` / model `{model}`",
        )


async def setup(bot: commands.Bot) -> None:
    bot.tree.add_command(
        AIUsageAdminGroup(
            service=AIUsageReportingService(
                bot.dependencies.repository,
                bot.dependencies.usage_service,
            ),
        )
    )
