from __future__ import annotations

import asyncio
from dataclasses import dataclass

import discord

from bot_discord.features.ai_usage.application.services import (
    AIUsageReportingService,
    LangSmithUsageError,
    LangSmithUsageLimitError,
    UsageReport,
)
from bot_discord.integrations.discord.ui.interaction import (
    safe_defer,
    safe_followup_send,
    safe_followup_send_message,
    safe_refresh_view,
    safe_send_message,
)
from utils.formatting import format_int_ptbr, format_money_usd

PERIOD_TYPES = ("hours", "days", "month")


def build_period_options(selected_period_type: str) -> list[discord.SelectOption]:
    return [
        discord.SelectOption(
            label=period_type,
            value=period_type,
            default=period_type == selected_period_type,
        )
        for period_type in PERIOD_TYPES
    ]


def render_report(report: UsageReport) -> str:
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


def build_report_embed(report: UsageReport) -> discord.Embed:
    embed = discord.Embed(
        title="Relatorio de uso IA",
        description=report.scope_label,
        colour=discord.Colour.green(),
    )
    embed.add_field(
        name="Periodo",
        value=(
            f"{report.start_time.strftime('%Y-%m-%d %H:%M UTC')}\n"
            f"{report.end_time.strftime('%Y-%m-%d %H:%M UTC')}"
        ),
        inline=False,
    )
    embed.add_field(name="Runs", value=format_int_ptbr(report.run_count), inline=True)
    embed.add_field(name="Prompt", value=format_int_ptbr(report.prompt_tokens), inline=True)
    embed.add_field(name="Completion", value=format_int_ptbr(report.completion_tokens), inline=True)
    embed.add_field(name="Total tokens", value=format_int_ptbr(report.total_tokens), inline=True)
    embed.add_field(name="Custo prompt", value=format_money_usd(report.prompt_cost), inline=True)
    embed.add_field(name="Custo total", value=format_money_usd(report.total_cost), inline=True)
    if report.model_breakdown:
        breakdown = "\n".join(
            f"{model}: {format_int_ptbr(runs)} runs | {format_money_usd(cost)}"
            for model, runs, cost in report.model_breakdown
        )
        embed.add_field(name="Top modelos", value=breakdown[:1024], inline=False)
    return embed


@dataclass(slots=True)
class PeriodSelection:
    period_type: str = "days"
    value: int = 7
    year: int | None = None


class ModelSelect(discord.ui.Select["AIUsageReportView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um provider/modelo configurado",
            options=options,
            min_values=1,
            max_values=1,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.values[0] == "__no_model__":
            await safe_send_message(
                self.view._interaction_scope,
                interaction,
                "Nenhum modelo configurado para este servidor.",
                ephemeral=True,
            )
            return
        provider, model = self.values[0].split("|", maxsplit=1)
        self.view.selected_provider = provider
        self.view.selected_model = model
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view._build_embed(),
        )


class PeriodModal(discord.ui.Modal, title="Configurar periodo do relatorio"):
    def __init__(self, *, view: "AIUsageReportView") -> None:
        super().__init__()
        self.view = view
        self.period_type = discord.ui.Label(
            text="Tipo de periodo",
            component=discord.ui.Select(
                placeholder="Selecione o tipo de periodo",
                options=build_period_options(view.period.period_type),
                min_values=1,
                max_values=1,
            ),
        )
        self.value = discord.ui.TextInput(
            label="Valor",
            min_length=1,
            max_length=3,
            placeholder="Ex.: 24, 7 ou 6",
        )
        self.year = discord.ui.TextInput(
            label="Ano (somente para month)",
            required=False,
            min_length=4,
            max_length=4,
            placeholder="Ex.: 2026",
        )
        self.value.default = str(view.period.value)
        self.year.default = str(view.period.year) if view.period.year is not None else ""
        self.add_item(self.period_type)
        self.add_item(self.value)
        self.add_item(self.year)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.view.author_id:
            await safe_send_message(
                self.view._interaction_scope,
                interaction,
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        try:
            value = int(str(self.value))
        except ValueError:
            await safe_send_message(
                self.view._interaction_scope,
                interaction,
                "Informe um valor numerico valido.",
                ephemeral=True,
            )
            return

        if value < 1 or value > 720:
            await safe_send_message(
                self.view._interaction_scope,
                interaction,
                "O valor deve estar entre 1 e 720.",
                ephemeral=True,
            )
            return

        period_type = self.period_type.component.values[0]
        year_text = str(self.year).strip()
        year = None
        if period_type == "month" and year_text:
            try:
                year = int(year_text)
            except ValueError:
                await safe_send_message(
                    self.view._interaction_scope,
                    interaction,
                    "O ano precisa ser numerico.",
                    ephemeral=True,
                )
                return

            if year < 2000 or year > 9999:
                await safe_send_message(
                    self.view._interaction_scope,
                    interaction,
                    "O ano deve estar entre 2000 e 9999.",
                    ephemeral=True,
                )
                return

        if not await safe_defer(
            self.view._interaction_scope,
            interaction,
            ephemeral=True,
            thinking=True,
        ):
            return

        self.view.period.period_type = period_type
        self.view.period.value = value
        self.view.period.year = year
        await self.view.refresh_message()
        await safe_followup_send(
            self.view._interaction_scope,
            interaction,
            "Periodo atualizado.",
            ephemeral=True,
        )


class AIUsageReportView(discord.ui.View):
    _interaction_scope = "ai_usage.panel"

    def __init__(
        self,
        *,
        author_id: int,
        guild_id: int,
        channel_id: int | None,
        usage_service: AIUsageReportingService,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.guild_id = guild_id
        self.channel_id = channel_id
        self.period = PeriodSelection()
        self.selected_provider: str | None = None
        self.selected_model: str | None = None
        self.usage_service = usage_service
        self.message: discord.Message | None = None
        self.model_select = ModelSelect(
            [
                discord.SelectOption(
                    label="Nenhum modelo configurado",
                    value="__no_model__",
                    description="Cadastre provider e modelo em /ai_analysis settings",
                )
            ]
        )
        self.model_select.disabled = True
        self.add_item(self.model_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await safe_send_message(
                self._interaction_scope,
                interaction,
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

    async def refresh_message(self) -> None:
        if self.message is None:
            return
        await self.message.edit(embed=await self._build_embed(), view=self)

    async def _sync_model_select(self) -> None:
        models = await self.usage_service.list_model_configs(self.guild_id)
        if not models:
            self.model_select.options = [
                discord.SelectOption(
                    label="Nenhum modelo configurado",
                    value="__no_model__",
                    description="Cadastre provider e modelo em /ai_analysis settings",
                )
            ]
            self.model_select.disabled = True
            self.model_select.placeholder = "Nenhum modelo disponivel"
            self.selected_provider = None
            self.selected_model = None
            return

        selected_still_exists = any(
            config.organization == self.selected_provider and config.model == self.selected_model
            for config in models
        )
        if self.selected_provider is not None and not selected_still_exists:
            self.selected_provider = None
            self.selected_model = None

        self.model_select.options = [
            discord.SelectOption(
                label=f"{config.organization} | {config.model}",
                value=f"{config.organization}|{config.model}",
                description="Ativa" if config.is_enabled else "Inativa",
                default=config.organization == self.selected_provider and config.model == self.selected_model,
            )
            for config in models[:25]
        ]
        self.model_select.disabled = False
        self.model_select.placeholder = "Selecione um provider/modelo configurado"

    async def _build_embed(self) -> discord.Embed:
        await self._sync_model_select()
        embed = discord.Embed(
            title="Painel de uso de IA",
            description="Configure o periodo e gere relatorios do canal, servidor ou provider/modelo.",
            colour=discord.Colour.dark_blue(),
        )
        embed.add_field(
            name="Periodo",
            value=(
                f"tipo=`{self.period.period_type}` | "
                f"valor=`{self.period.value}` | "
                f"ano=`{self.period.year or '-'}'"
            ),
            inline=False,
        )
        embed.add_field(
            name="Provider/modelo selecionado",
            value=(
                f"`{self.selected_provider}` / `{self.selected_model}`"
                if self.selected_provider and self.selected_model
                else "Nenhum provider/modelo selecionado."
            ),
            inline=False,
        )
        embed.add_field(
            name="Escopos",
            value=(
                f"Canal atual: <#{self.channel_id}>\n" if self.channel_id else "Canal atual indisponivel.\n"
            )
            + "Servidor atual: disponivel\nProvider/modelo: requer selecao acima",
            inline=False,
        )
        return embed

    async def send(self, interaction: discord.Interaction) -> None:
        message = await safe_followup_send_message(
            self._interaction_scope,
            interaction,
            embed=await self._build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        if message is None:
            return
        self.message = message

    async def _send_report(
        self,
        interaction: discord.Interaction,
        *,
        channel_id: int | None,
        provider: str | None,
        model: str | None,
        scope_label: str,
    ) -> None:
        if not await safe_defer(
            self._interaction_scope,
            interaction,
            ephemeral=True,
            thinking=True,
        ):
            return

        try:
            report = await asyncio.to_thread(
                self.usage_service.build_report,
                guild_id=self.guild_id,
                period_type=self.period.period_type,
                value=self.period.value,
                year=self.period.year,
                channel_id=channel_id,
                provider=provider,
                model=model,
                scope_label=scope_label,
            )
        except LangSmithUsageLimitError as exc:
            await safe_followup_send(self._interaction_scope, interaction, str(exc), ephemeral=True)
            return
        except LangSmithUsageError as exc:
            await safe_followup_send(self._interaction_scope, interaction, str(exc), ephemeral=True)
            return

        await safe_followup_send(
            self._interaction_scope,
            interaction,
            embed=build_report_embed(report),
            ephemeral=True,
        )

    @discord.ui.button(label="Configurar periodo", style=discord.ButtonStyle.primary, row=2)
    async def period_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(PeriodModal(view=self))

    @discord.ui.button(label="Relatorio do canal", style=discord.ButtonStyle.secondary, row=2)
    async def channel_report_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.channel_id is None:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Canal atual indisponivel.",
                ephemeral=True,
            )
            return
        await self._send_report(
            interaction,
            channel_id=self.channel_id,
            provider=None,
            model=None,
            scope_label=f"canal {self.channel_id}",
        )

    @discord.ui.button(label="Relatorio do servidor", style=discord.ButtonStyle.secondary, row=3)
    async def server_report_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await self._send_report(
            interaction,
            channel_id=None,
            provider=None,
            model=None,
            scope_label=f"servidor {self.guild_id}",
        )

    @discord.ui.button(label="Relatorio do modelo", style=discord.ButtonStyle.success, row=3)
    async def model_report_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if not self.selected_provider or not self.selected_model:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Selecione um provider/modelo antes de gerar este relatorio.",
                ephemeral=True,
            )
            return
        await self._send_report(
            interaction,
            channel_id=None,
            provider=self.selected_provider,
            model=self.selected_model,
            scope_label=f"provider `{self.selected_provider}` / model `{self.selected_model}`",
        )
