from __future__ import annotations

import asyncio

import discord
from discord import app_commands

from bot_discord.services.guild_sync import ensure_guild_exists
from config import get_settings
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.langsmith_usage import (
    LangSmithUsageError,
    LangSmithUsageLimitError,
    LangSmithUsageService,
    UsageReport,
)
from utils.formatting import format_int_ptbr, format_money_usd


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class AIUsageAdminGroup(app_commands.Group):
    def __init__(self, repository: AiAnalysisRepository) -> None:
        super().__init__(
            name="ai_usage",
            description="Consultar consumo de tokens e custos da IA",
        )
        self.repository = repository
        self.usage_service = LangSmithUsageService(get_settings())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild_id is None or permissions is None or not permissions.administrator:
            await interaction.response.send_message(
                "Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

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
        hours: int,
        channel_id: int | None,
        scope_label: str,
    ) -> None:
        if interaction.guild_id is None:
            raise RuntimeError("Guild context is required for this command.")

        await interaction.response.defer(thinking=True)
        await self._ensure_guild(interaction)

        try:
            report = await asyncio.to_thread(
                self.usage_service.build_report,
                guild_id=interaction.guild_id,
                hours=hours,
                channel_id=channel_id,
                scope_label=scope_label,
            )
        except LangSmithUsageLimitError as exc:
            await interaction.followup.send(str(exc))
            return
        except LangSmithUsageError as exc:
            await interaction.followup.send(
                str(exc),
                ephemeral=True,
            )
            return

        await interaction.followup.send(self._render_report(report))

    @app_commands.command(
        name="channel_report",
        description="Publica no canal atual o consumo de IA deste canal.",
    )
    async def channel_report(
        self,
        interaction: discord.Interaction,
        hours: app_commands.Range[int, 1, 720] = 24,
    ) -> None:
        if interaction.channel is None:
            raise RuntimeError("Channel context is required for this command.")

        await self._send_report(
            interaction,
            hours=hours,
            channel_id=interaction.channel.id,
            scope_label=f"canal #{interaction.channel}",
        )

    @app_commands.command(
        name="server_report",
        description="Publica no canal atual o consumo de IA agregado do servidor.",
    )
    async def server_report(
        self,
        interaction: discord.Interaction,
        hours: app_commands.Range[int, 1, 720] = 24,
    ) -> None:
        guild_name = interaction.guild.name if interaction.guild is not None else str(interaction.guild_id)
        await self._send_report(
            interaction,
            hours=hours,
            channel_id=None,
            scope_label=f"servidor {guild_name}",
        )
