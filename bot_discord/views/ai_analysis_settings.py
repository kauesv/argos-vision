from dataclasses import dataclass

import discord

from bot_discord.services.ai_analysis_setup import AIAnalysisSetupService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


@dataclass(frozen=True, slots=True)
class AIAnalysisSettingsSnapshot:
    guild_name: str
    guild_status_label: str
    service_status_label: str
    checklist_lines: list[str]
    watched_channels: list[str]
    log_channels: list[str]
    platforms: list[str]
    rules: list[str]
    setup_summary: str
    status_label: str
    progress_label: str
    next_steps: list[str]


def _truncate_list(values: list[str], *, limit: int = 5) -> list[str]:
    if len(values) <= limit:
        return values
    remaining = len(values) - limit
    return [*values[:limit], f"... e mais {remaining} item(ns)"]


class AIAnalysisSettingsView(discord.ui.View):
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
        self.setup_service = AIAnalysisSetupService(repository)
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

    async def _sync_toggle_button(self) -> None:
        status = await self.setup_service.get_status(self.guild_id)
        if not status.guild_enabled:
            self.toggle_service_button.label = "Guild inativa"
            self.toggle_service_button.style = discord.ButtonStyle.secondary
            self.toggle_service_button.disabled = True
            return

        self.toggle_service_button.disabled = False
        if status.ai_analysis_enabled:
            self.toggle_service_button.label = "Desativar servico"
            self.toggle_service_button.style = discord.ButtonStyle.danger
        else:
            self.toggle_service_button.label = "Ativar servico"
            self.toggle_service_button.style = discord.ButtonStyle.success

    async def _build_snapshot(self) -> AIAnalysisSettingsSnapshot:
        guild = await self.repository.guilds.get_guild(self.guild_id)
        channel_configs = await self.repository.channels.list_channel_configs(self.guild_id)
        log_configs = await self.repository.audits.list_log_channel_configs(self.guild_id)
        platform_configs = await self.repository.platforms.list_platform_configs(self.guild_id)
        rules = await self.repository.rules.list_rules(self.guild_id)
        setup_status = await self.setup_service.get_status(self.guild_id)

        watched_channels = _truncate_list(
            [
                f"<#{config.channel_id}> ({config.collection_minutes}m)"
                for config in channel_configs
            ]
        )
        log_channels = _truncate_list(
            [f"<#{config.channel_id}> ({config.log_type})" for config in log_configs]
        )
        platforms = _truncate_list(
            [
                f"`{config.id}` {config.organization}/{config.model}"
                f"{' [ativa]' if config.is_enabled else ''}"
                for config in platform_configs
            ]
        )
        rules_preview = _truncate_list(
            [
                f"`{rule.id}` {rule.rule_type}/{rule.action_type}/{rule.severity}"
                for rule in rules
            ]
        )

        next_steps = setup_status.missing_steps or ["Nenhuma pendencia obrigatoria."]
        checklist_lines = [
            f"[{'x' if setup_status.has_watched_channel else ' '}] Canal monitorado",
            f"[{'x' if setup_status.has_enabled_platform else ' '}] Plataforma ativa",
            f"[{'x' if setup_status.has_rules else ' '}] Regra cadastrada",
        ]

        return AIAnalysisSettingsSnapshot(
            guild_name=guild.name if guild else str(self.guild_id),
            guild_status_label="Ativa" if setup_status.guild_enabled else "Inativa",
            service_status_label="Ativo" if setup_status.ai_analysis_enabled else "Desativado",
            checklist_lines=checklist_lines,
            watched_channels=watched_channels,
            log_channels=log_channels,
            platforms=platforms,
            rules=rules_preview,
            setup_summary=(
                f"Obrigatorio concluido: {setup_status.progress_label} | "
                f"canais={setup_status.watched_channels_count} | "
                f"plataformas={setup_status.platforms_count} "
                f"(ativas={setup_status.enabled_platforms_count}) | "
                f"regras={setup_status.rules_count}"
            ),
            status_label="Pronto" if setup_status.is_ready else "Pendente",
            progress_label=setup_status.progress_label,
            next_steps=next_steps,
        )

    async def _build_embed(self) -> discord.Embed:
        snapshot = await self._build_snapshot()
        await self._sync_toggle_button()
        colour = discord.Colour.green() if snapshot.status_label == "Pronto" else discord.Colour.orange()
        embed = discord.Embed(
            title="Configuracao de analise por IA",
            description=snapshot.setup_summary,
            colour=colour,
        )
        embed.add_field(name="Servidor", value=snapshot.guild_name, inline=False)
        embed.add_field(name="Guild", value=snapshot.guild_status_label, inline=True)
        embed.add_field(name="Servico", value=snapshot.service_status_label, inline=True)
        embed.add_field(
            name="Status",
            value=f"{snapshot.status_label} ({snapshot.progress_label})",
            inline=False,
        )
        embed.add_field(
            name="Checklist obrigatorio",
            value="\n".join(snapshot.checklist_lines),
            inline=False,
        )
        embed.add_field(
            name="Canais monitorados",
            value="\n".join(snapshot.watched_channels) if snapshot.watched_channels else "Nenhum canal monitorado.",
            inline=False,
        )
        embed.add_field(
            name="Plataformas",
            value="\n".join(snapshot.platforms) if snapshot.platforms else "Nenhuma plataforma configurada.",
            inline=False,
        )
        embed.add_field(
            name="Regras",
            value="\n".join(snapshot.rules) if snapshot.rules else "Nenhuma regra configurada.",
            inline=False,
        )
        embed.add_field(
            name="Canais de log",
            value="\n".join(snapshot.log_channels) if snapshot.log_channels else "Nenhum canal de log configurado.",
            inline=False,
        )
        embed.add_field(
            name="Proximos passos",
            value="\n".join(snapshot.next_steps),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Atualizar status", style=discord.ButtonStyle.primary)
    async def refresh_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(embed=await self._build_embed(), view=self)

    @discord.ui.button(label="Alternar servico", style=discord.ButtonStyle.secondary)
    async def toggle_service_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        status = await self.setup_service.get_status(self.guild_id)
        if not status.guild_enabled:
            await interaction.response.send_message(
                "A guild esta inativa no sistema. O servico de analise por IA permanece desativado.",
                ephemeral=True,
            )
            return

        updated = await self.setup_service.set_service_enabled(
            self.guild_id,
            is_enabled=not status.ai_analysis_enabled,
        )
        action = "ativado" if updated.ai_analysis_enabled else "desativado"
        await interaction.response.edit_message(embed=await self._build_embed(), view=self)
        await interaction.followup.send(
            f"Servico de analise por IA {action} para este servidor.",
            ephemeral=True,
        )

    @discord.ui.button(label="Guia canal", style=discord.ButtonStyle.secondary)
    async def channel_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_message(
            "Use `/ai_analysis channel_watch channel:#canal minutes:5` para iniciar o monitoramento.",
            ephemeral=True,
        )

    @discord.ui.button(label="Guia plataforma", style=discord.ButtonStyle.secondary)
    async def platform_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_message(
            "Use `/ai_analysis platform_add organization:OpenAI model:gpt-4.1-mini api_key:sua_chave` para ativar a IA.",
            ephemeral=True,
        )

    @discord.ui.button(label="Guia regra", style=discord.ButtonStyle.secondary)
    async def rule_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_message(
            "Use `/ai_analysis rule_add rule_type:spam violation_description:... action_type:notification severity:medium` para criar a primeira regra.",
            ephemeral=True,
        )

    async def send(self, interaction: discord.Interaction) -> None:
        message = await interaction.followup.send(
            embed=await self._build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        self.message = message
