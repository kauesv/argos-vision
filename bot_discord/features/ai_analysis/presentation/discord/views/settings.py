import discord

from bot_discord.features.ai_analysis.application.dto import AIAnalysisSettingsSnapshot
from bot_discord.features.ai_analysis.application.services import (
    AIAnalysisConfigurationService,
)
from bot_discord.integrations.discord.ui.interaction import (
    safe_followup_send,
    safe_refresh_view,
    safe_send_message,
)
from bot_discord.integrations.discord.choices import (
    ACTION_CHOICES,
    AI_PROVIDER_CHOICES,
    LOG_TYPE_CHOICES,
    RULE_TYPE_CHOICES,
    SEVERITY_CHOICES,
)
from domain.models import (
    AIAnalysisChannelConfig,
    AIAnalysisLogChannelConfig,
    AIAnalysisPlatformConfig,
    AIAnalysisRuleConfig,
)


class ManagedView(discord.ui.View):
    _interaction_scope = "ai_analysis.settings"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.service = service
        self.guild_id = guild_id
        self.settings_view = settings_view
        self.message: discord.Message | None = None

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

    async def _send_panel(
        self,
        interaction: discord.Interaction,
        *,
        embed: discord.Embed,
    ) -> None:
        await safe_send_message(
            self._interaction_scope,
            interaction,
            embed=embed,
            view=self,
            ephemeral=True,
        )
        self.message = await interaction.original_response()

    async def _refresh_message(self) -> None:
        if self.message is None:
            return
        await self.message.edit(embed=await self.build_embed(), view=self)

    async def build_embed(self) -> discord.Embed:
        raise NotImplementedError


class ChannelWatchModal(discord.ui.Modal, title="Configurar canal monitorado"):
    minutes = discord.ui.TextInput(
        label="Intervalo em minutos",
        min_length=1,
        max_length=3,
        placeholder="Ex.: 5",
    )

    def __init__(
        self,
        *,
        channel_id: int,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        existing_minutes: int | None = None,
    ) -> None:
        super().__init__()
        self.channel_id = channel_id
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        if existing_minutes is not None:
            self.minutes.default = str(existing_minutes)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        try:
            minutes = int(str(self.minutes))
        except ValueError:
            await interaction.response.send_message(
                "Informe um numero inteiro entre 1 e 120.",
                ephemeral=True,
            )
            return

        if minutes < 1 or minutes > 120:
            await interaction.response.send_message(
                "O intervalo deve estar entre 1 e 120 minutos.",
                ephemeral=True,
            )
            return

        config = await self.service.set_channel_interval(
            guild_id=self.guild_id,
            channel_id=self.channel_id,
            collection_minutes=minutes,
        )

        await self.settings_view.refresh_message()
        await interaction.response.send_message(
            f"Canal <#{config.channel_id}> configurado para coleta a cada {config.collection_minutes} minuto(s).",
            ephemeral=True,
        )


class PlatformConfigModal(discord.ui.Modal, title="Cadastrar plataforma de IA"):
    model = discord.ui.TextInput(
        label="Modelo",
        min_length=1,
        max_length=120,
        placeholder="Ex.: gpt-4.1-mini",
    )
    api_key = discord.ui.TextInput(
        label="API key",
        min_length=1,
        max_length=300,
        style=discord.TextStyle.paragraph,
        placeholder="Cole a chave da plataforma",
    )

    def __init__(
        self,
        *,
        provider: str,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
        existing: AIAnalysisPlatformConfig | None = None,
    ) -> None:
        super().__init__()
        self.provider = provider
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id
        if existing is not None:
            self.model.default = existing.model
            self.api_key.default = existing.api_key

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        config = await self.service.upsert_platform_config(
            guild_id=self.guild_id,
            organization=self.provider,
            model=str(self.model),
            api_key=str(self.api_key),
            is_enabled=True,
        )

        await self.settings_view.refresh_message()
        await interaction.response.send_message(
            f"Plataforma `{config.organization}` salva com o modelo `{config.model}` e marcada como ativa.",
            ephemeral=True,
        )


class RuleCreateModal(discord.ui.Modal, title="Cadastrar regra de analise"):
    violation_description = discord.ui.TextInput(
        label="Descricao da violacao",
        min_length=1,
        max_length=1000,
        style=discord.TextStyle.paragraph,
        placeholder="Explique o que a IA deve identificar.",
    )

    def __init__(
        self,
        *,
        rule_type: str,
        action_type: str,
        severity: str,
        guild_id: int,
        service: AIAnalysisConfigurationService,
        settings_view: "AIAnalysisSettingsView",
        author_id: int,
    ) -> None:
        super().__init__()
        self.rule_type = rule_type
        self.action_type = action_type
        self.severity = severity
        self.guild_id = guild_id
        self.service = service
        self.settings_view = settings_view
        self.author_id = author_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Apenas quem executou o comando pode usar este modal.",
                ephemeral=True,
            )
            return

        rule = await self.service.upsert_rule(
            guild_id=self.guild_id,
            rule_type=self.rule_type,
            violation_description=str(self.violation_description),
            action_type=self.action_type,
            severity=self.severity,
        )

        await self.settings_view.refresh_message()
        await interaction.response.send_message(
            f"Regra `{rule.rule_type}` salva com acao `{rule.action_type}` e severidade `{rule.severity}`.",
            ephemeral=True,
        )


class WatchChannelSelect(discord.ui.ChannelSelect["ChannelManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text],
            placeholder="Selecione um canal para monitorar",
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel = self.values[0]
        self.view.selected_channel_id = channel.id
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingWatchedChannelSelect(discord.ui.Select["ChannelManagementView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione um canal monitorado",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_existing_channel_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class LogChannelSelect(discord.ui.ChannelSelect["LogManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            channel_types=[discord.ChannelType.text],
            placeholder="Selecione um canal de log",
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel = self.values[0]
        self.view.selected_channel_id = channel.id
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class LogTypeSelect(discord.ui.Select["LogManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione o tipo de log",
            options=[discord.SelectOption(label=choice.name, value=choice.value) for choice in LOG_TYPE_CHOICES],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_log_type = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingLogConfigSelect(discord.ui.Select["LogManagementView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma configuracao de log existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        channel_id, log_type = self.values[0].split(":", maxsplit=1)
        self.view.selected_existing_channel_id = int(channel_id)
        self.view.selected_existing_log_type = log_type
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ProviderSelect(discord.ui.Select["PlatformManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione um provider",
            options=[discord.SelectOption(label=choice.name, value=choice.value) for choice in AI_PROVIDER_CHOICES],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_provider = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingPlatformSelect(discord.ui.Select["PlatformManagementView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma plataforma existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_platform_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class RuleTypeSelect(discord.ui.Select["RuleManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione o tipo da regra",
            options=[discord.SelectOption(label=choice.name, value=choice.value) for choice in RULE_TYPE_CHOICES],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_rule_type = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class RuleActionSelect(discord.ui.Select["RuleManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione a acao",
            options=[discord.SelectOption(label=choice.name, value=choice.value) for choice in ACTION_CHOICES],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_action_type = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class RuleSeveritySelect(discord.ui.Select["RuleManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione a severidade",
            options=[discord.SelectOption(label=choice.name, value=choice.value) for choice in SEVERITY_CHOICES],
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_severity = self.values[0]
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ExistingRuleSelect(discord.ui.Select["RuleManagementView"]):
    def __init__(self, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder="Selecione uma regra existente",
            options=options,
            min_values=1,
            max_values=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.selected_rule_id = int(self.values[0])
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class ChannelManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.channels"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_channel_id: int | None = None
        self.selected_existing_channel_id: int | None = None
        self.add_item(WatchChannelSelect())

        self.existing_channel_select: ExistingWatchedChannelSelect | None = None
        self._hydrate_existing_channel_select([])

    def _hydrate_existing_channel_select(self, configs: list[AIAnalysisChannelConfig]) -> None:
        if self.existing_channel_select is not None:
            self.remove_item(self.existing_channel_select)
            self.existing_channel_select = None

        if not configs:
            return

        options = [
            discord.SelectOption(
                label=f"#{config.channel_id} | {config.collection_minutes}m",
                value=str(config.channel_id),
                description=f"Canal {config.channel_id}",
            )
            for config in configs[:25]
        ]
        self.existing_channel_select = ExistingWatchedChannelSelect(options)
        self.add_item(self.existing_channel_select)

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_channel_configs(self.guild_id)
        self._hydrate_existing_channel_select(configs)
        watched_lines = [
            f"<#{config.channel_id}> | intervalo `{config.collection_minutes}m`"
            for config in configs
        ]
        embed = discord.Embed(
            title="Configurar canais monitorados",
            description="Selecione um canal para cadastrar ou escolha um canal existente para editar/remover.",
            colour=discord.Colour.blurple(),
        )
        embed.add_field(
            name="Selecionado para cadastro",
            value=f"<#{self.selected_channel_id}>" if self.selected_channel_id else "Nenhum canal selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Selecionado existente",
            value=(
                f"<#{self.selected_existing_channel_id}>"
                if self.selected_existing_channel_id
                else "Nenhum canal monitorado selecionado."
            ),
            inline=False,
        )
        embed.add_field(
            name="Canais atuais",
            value="\n".join(watched_lines) if watched_lines else "Nenhum canal monitorado.",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar ou atualizar", style=discord.ButtonStyle.success)
    async def upsert_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal antes de cadastrar ou atualizar.",
                ephemeral=True,
            )
            return

        existing = await self.service.get_channel_config(self.guild_id, self.selected_channel_id)
        await interaction.response.send_modal(
            ChannelWatchModal(
                channel_id=self.selected_channel_id,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                existing_minutes=existing.collection_minutes if existing else None,
            )
        )

    @discord.ui.button(label="Editar intervalo", style=discord.ButtonStyle.primary)
    async def edit_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal monitorado antes de editar o intervalo.",
                ephemeral=True,
            )
            return

        existing = await self.service.get_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
        )
        if existing is None:
            await interaction.response.send_message(
                "O canal selecionado nao esta mais monitorado.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            ChannelWatchModal(
                channel_id=existing.channel_id,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                existing_minutes=existing.collection_minutes,
            )
        )

    @discord.ui.button(label="Remover canal", style=discord.ButtonStyle.danger)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None:
            await interaction.response.send_message(
                "Selecione um canal monitorado antes de remover.",
                ephemeral=True,
            )
            return

        await self.service.remove_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
        )
        self.selected_existing_channel_id = None
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await interaction.followup.send("Canal removido do monitoramento.", ephemeral=True)


class LogManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.logs"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_channel_id: int | None = None
        self.selected_log_type: str | None = None
        self.selected_existing_channel_id: int | None = None
        self.selected_existing_log_type: str | None = None
        self.add_item(LogChannelSelect())
        self.add_item(LogTypeSelect())

        self.existing_log_select: ExistingLogConfigSelect | None = None
        self._hydrate_existing_log_select([])

    def _hydrate_existing_log_select(self, configs: list[AIAnalysisLogChannelConfig]) -> None:
        if self.existing_log_select is not None:
            self.remove_item(self.existing_log_select)
            self.existing_log_select = None

        if not configs:
            return

        options = [
            discord.SelectOption(
                label=f"#{config.channel_id} | {config.log_type}",
                value=f"{config.channel_id}:{config.log_type}",
                description=f"Canal {config.channel_id}",
            )
            for config in configs[:25]
        ]
        self.existing_log_select = ExistingLogConfigSelect(options)
        self.add_item(self.existing_log_select)

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_log_channel_configs(self.guild_id)
        self._hydrate_existing_log_select(configs)
        lines = [f"<#{config.channel_id}> | tipo `{config.log_type}`" for config in configs]
        embed = discord.Embed(
            title="Configurar canais de log",
            description="Escolha um canal e um tipo de log para cadastrar ou selecione uma configuracao existente para remover.",
            colour=discord.Colour.gold(),
        )
        embed.add_field(
            name="Canal selecionado",
            value=f"<#{self.selected_channel_id}>" if self.selected_channel_id else "Nenhum canal selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Tipo selecionado",
            value=f"`{self.selected_log_type}`" if self.selected_log_type else "Nenhum tipo selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Canais de log atuais",
            value="\n".join(lines) if lines else "Nenhum canal de log configurado.",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Adicionar log", style=discord.ButtonStyle.success)
    async def add_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_channel_id is None or self.selected_log_type is None:
            await interaction.response.send_message(
                "Selecione um canal e um tipo de log antes de adicionar.",
                ephemeral=True,
            )
            return

        config = await self.service.upsert_log_channel_config(
            guild_id=self.guild_id,
            channel_id=self.selected_channel_id,
            log_type=self.selected_log_type,
        )
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await interaction.followup.send(
            f"Canal de log <#{config.channel_id}> configurado para `{config.log_type}`.",
            ephemeral=True,
        )

    @discord.ui.button(label="Remover log", style=discord.ButtonStyle.danger)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_existing_channel_id is None or self.selected_existing_log_type is None:
            await interaction.response.send_message(
                "Selecione uma configuracao de log existente antes de remover.",
                ephemeral=True,
            )
            return

        await self.service.remove_log_channel_config(
            self.guild_id,
            self.selected_existing_channel_id,
            self.selected_existing_log_type,
        )
        self.selected_existing_channel_id = None
        self.selected_existing_log_type = None
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await interaction.followup.send("Configuracao de log removida.", ephemeral=True)


class PlatformManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.platforms"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_provider: str | None = None
        self.selected_platform_id: int | None = None
        self.add_item(ProviderSelect())

        self.existing_platform_select: ExistingPlatformSelect | None = None
        self._hydrate_existing_platform_select([])

    def _hydrate_existing_platform_select(self, configs: list[AIAnalysisPlatformConfig]) -> None:
        if self.existing_platform_select is not None:
            self.remove_item(self.existing_platform_select)
            self.existing_platform_select = None

        if not configs:
            return

        options = [
            discord.SelectOption(
                label=f"{config.organization} | {config.model}",
                value=str(config.id),
                description="Ativa" if config.is_enabled else "Inativa",
            )
            for config in configs[:25]
        ]
        self.existing_platform_select = ExistingPlatformSelect(options)
        self.add_item(self.existing_platform_select)

    async def build_embed(self) -> discord.Embed:
        configs = await self.service.list_platform_configs(self.guild_id)
        self._hydrate_existing_platform_select(configs)
        lines = [
            f"`{config.id}` {config.organization}/{config.model} {'[ativa]' if config.is_enabled else '[inativa]'}"
            for config in configs
        ]
        embed = discord.Embed(
            title="Configurar plataformas de IA",
            description="Escolha um provider para cadastrar/atualizar ou selecione uma plataforma existente para alternar o status.",
            colour=discord.Colour.teal(),
        )
        embed.add_field(
            name="Provider selecionado",
            value=f"`{self.selected_provider}`" if self.selected_provider else "Nenhum provider selecionado.",
            inline=False,
        )
        embed.add_field(
            name="Plataformas atuais",
            value="\n".join(lines) if lines else "Nenhuma plataforma configurada.",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Cadastrar ou atualizar", style=discord.ButtonStyle.success)
    async def upsert_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_provider is None:
            await interaction.response.send_message(
                "Selecione um provider antes de cadastrar ou atualizar.",
                ephemeral=True,
            )
            return

        existing = await self.service.get_platform_config(self.guild_id, self.selected_provider)
        await interaction.response.send_modal(
            PlatformConfigModal(
                provider=self.selected_provider,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
                existing=existing,
            )
        )

    @discord.ui.button(label="Alternar status", style=discord.ButtonStyle.primary)
    async def toggle_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_platform_id is None:
            await interaction.response.send_message(
                "Selecione uma plataforma existente antes de alternar o status.",
                ephemeral=True,
            )
            return

        existing = await self.service.get_platform_config_by_id(
            self.guild_id,
            self.selected_platform_id,
        )
        if existing is None:
            await interaction.response.send_message(
                "A plataforma selecionada nao existe mais.",
                ephemeral=True,
            )
            return

        guard, updated = await self.service.set_platform_enabled_checked(
            self.guild_id,
            existing.id,
            is_enabled=not existing.is_enabled,
        )
        if not guard.allowed:
            await interaction.response.send_message(guard.message, ephemeral=True)
            return
        if updated is None:
            await interaction.response.send_message(
                "Nao foi possivel atualizar a plataforma selecionada.",
                ephemeral=True,
            )
            return

        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await interaction.followup.send(
            f"Plataforma `{updated.organization}` agora esta {'ativa' if updated.is_enabled else 'inativa'}.",
            ephemeral=True,
        )


class RuleManagementView(ManagedView):
    _interaction_scope = "ai_analysis.settings.rules"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        settings_view: "AIAnalysisSettingsView",
    ) -> None:
        super().__init__(
            author_id=author_id,
            service=service,
            guild_id=guild_id,
            settings_view=settings_view,
        )
        self.selected_rule_type: str | None = None
        self.selected_action_type: str | None = None
        self.selected_severity: str | None = None
        self.selected_rule_id: int | None = None
        self.add_item(RuleTypeSelect())
        self.add_item(RuleActionSelect())
        self.add_item(RuleSeveritySelect())

        self.existing_rule_select: ExistingRuleSelect | None = None
        self._hydrate_existing_rule_select([])

    def _hydrate_existing_rule_select(self, rules: list[AIAnalysisRuleConfig]) -> None:
        if self.existing_rule_select is not None:
            self.remove_item(self.existing_rule_select)
            self.existing_rule_select = None

        if not rules:
            return

        options = [
            discord.SelectOption(
                label=f"{rule.rule_type} | {rule.action_type} | {rule.severity}",
                value=str(rule.id),
                description=f"Regra {rule.id}",
            )
            for rule in rules[:25]
        ]
        self.existing_rule_select = ExistingRuleSelect(options)
        self.add_item(self.existing_rule_select)

    async def build_embed(self) -> discord.Embed:
        rules = await self.service.list_rules(self.guild_id)
        self._hydrate_existing_rule_select(rules)
        lines = [
            f"`{rule.id}` {rule.rule_type}/{rule.action_type}/{rule.severity} - {rule.violation_description}"
            for rule in rules
        ]
        embed = discord.Embed(
            title="Configurar regras de analise",
            description="Escolha tipo, acao e severidade para cadastrar uma nova regra. Para remover, selecione uma regra existente.",
            colour=discord.Colour.red(),
        )
        embed.add_field(
            name="Nova regra",
            value=(
                f"tipo=`{self.selected_rule_type or '-'}`\n"
                f"acao=`{self.selected_action_type or '-'}`\n"
                f"severidade=`{self.selected_severity or '-'}`"
            ),
            inline=False,
        )
        embed.add_field(
            name="Regras atuais",
            value="\n".join(lines) if lines else "Nenhuma regra configurada.",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Criar regra", style=discord.ButtonStyle.success)
    async def create_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if not self.selected_rule_type or not self.selected_action_type or not self.selected_severity:
            await interaction.response.send_message(
                "Selecione tipo, acao e severidade antes de criar a regra.",
                ephemeral=True,
            )
            return

        await interaction.response.send_modal(
            RuleCreateModal(
                rule_type=self.selected_rule_type,
                action_type=self.selected_action_type,
                severity=self.selected_severity,
                guild_id=self.guild_id,
                service=self.service,
                settings_view=self.settings_view,
                author_id=self.author_id,
            )
        )

    @discord.ui.button(label="Remover regra", style=discord.ButtonStyle.danger)
    async def remove_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if self.selected_rule_id is None:
            await interaction.response.send_message(
                "Selecione uma regra existente antes de remover.",
                ephemeral=True,
            )
            return

        guard = await self.service.remove_rule_checked(self.guild_id, self.selected_rule_id)
        if not guard.allowed:
            await interaction.response.send_message(guard.message, ephemeral=True)
            return

        self.selected_rule_id = None
        await self.settings_view.refresh_message()
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )
        await interaction.followup.send("Regra removida com sucesso.", ephemeral=True)


class AIAnalysisSettingsView(discord.ui.View):
    _interaction_scope = "ai_analysis.settings"

    def __init__(
        self,
        *,
        author_id: int,
        service: AIAnalysisConfigurationService,
        guild_id: int,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.service = service
        self.guild_id = guild_id
        self.message: discord.Message | None = None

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

    async def _sync_toggle_button(self) -> None:
        status = await self.service.get_setup_status(self.guild_id)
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
        return await self.service.get_settings_snapshot(self.guild_id)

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

    @discord.ui.button(label="Atualizar status", style=discord.ButtonStyle.primary, row=0)
    async def refresh_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self._build_embed(),
        )

    @discord.ui.button(label="Alternar servico", style=discord.ButtonStyle.secondary, row=0)
    async def toggle_service_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        status = await self.service.get_setup_status(self.guild_id)
        if not status.guild_enabled:
            await interaction.response.send_message(
                "A guild esta inativa no sistema. O servico de analise por IA permanece desativado.",
                ephemeral=True,
            )
            return

        updated = await self.service.set_service_enabled(
            self.guild_id,
            is_enabled=not status.ai_analysis_enabled,
        )
        action = "ativado" if updated.ai_analysis_enabled else "desativado"
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self._build_embed(),
        )
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Servico de analise por IA {action} para este servidor.",
            ephemeral=True,
        )

    @discord.ui.button(label="Configurar canais", style=discord.ButtonStyle.secondary, row=1)
    async def channel_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = ChannelManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar logs", style=discord.ButtonStyle.secondary, row=1)
    async def log_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = LogManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar plataforma", style=discord.ButtonStyle.secondary, row=2)
    async def platform_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = PlatformManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    @discord.ui.button(label="Configurar regra", style=discord.ButtonStyle.secondary, row=2)
    async def rule_guide_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        view = RuleManagementView(
            author_id=self.author_id,
            service=self.service,
            guild_id=self.guild_id,
            settings_view=self,
        )
        await view._send_panel(interaction, embed=await view.build_embed())

    async def send(self, interaction: discord.Interaction) -> None:
        message = await interaction.followup.send(
            embed=await self._build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        self.message = message
