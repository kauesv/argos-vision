from __future__ import annotations

import asyncio

import discord
from discord import app_commands

from bot_discord.commands.support.admin_group import BaseAdminGroup
from bot_discord.services.guild_sync import ensure_guild_exists
from config import get_settings
from domain.choices import AI_PROVIDER_CHOICES
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.langsmith_usage import (
    LangSmithUsageError,
    LangSmithUsageLimitError,
    LangSmithUsageService,
    UsageReport,
)
from utils.formatting import format_int_ptbr, format_money_usd

PERIOD_TYPE_CHOICES = [
    app_commands.Choice(name="hours", value="hours"),
    app_commands.Choice(name="days", value="days"),
    app_commands.Choice(name="month", value="month"),
]


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class AIUsageAdminGroup(BaseAdminGroup):
    def __init__(self, repository: AiAnalysisRepository) -> None:
        super().__init__(
            name="ai_usage",
            description="Consultar consumo de tokens e custos da IA",
            log_scope="ai_usage",
        )
        self.repository = repository
        self.usage_service = LangSmithUsageService(get_settings())

    async def _ensure_guild(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")
        await ensure_guild_exists(self.repository, interaction.guild)

    @classmethod
    def _render_report(cls, report: UsageReport) -> str:
        lines = [
            f"Relatorio de uso IA - {report.scope_label}",
            (
                "Periodo: "
                f"{report.start_time.strftime('%Y-%m-%d %H:%M UTC')} -> "
                f"{report.end_time.strftime('%Y-%m-%d %H:%M UTC')}"
            ),
            f"Runs LLM: {format_int_ptbr(report.run_count)}",
            f"Prompt tokens: {format_int_ptbr(report.prompt_tokens)}",
            f"Completion tokens: {format_int_ptbr(report.completion_tokens)}",
            f"Total tokens: {format_int_ptbr(report.total_tokens)}",
            f"Custo prompt: {format_money_usd(report.prompt_cost)}",
            f"Custo completion: {format_money_usd(report.completion_cost)}",
            f"Custo total: {format_money_usd(report.total_cost)}",
        ]

        if report.model_breakdown:
            lines.append("Top modelos:")
            lines.extend(
                f"- {model}: {format_int_ptbr(runs)} runs | {format_money_usd(cost)}"
                for model, runs, cost in report.model_breakdown
            )

        return "\n".join(lines)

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
                self.usage_service.build_report,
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
            await interaction.followup.send(str(exc), ephemeral=ephemeral)
            return
        except LangSmithUsageError as exc:
            await interaction.followup.send(
                str(exc),
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            self._render_report(report),
            ephemeral=ephemeral,
        )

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
        name="details_platform",
        description="Detalhes do consumo de IA filtrando por provider e modelo.",
    )
    @app_commands.choices(provider=AI_PROVIDER_CHOICES, period_type=PERIOD_TYPE_CHOICES)
    async def details_platform(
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
