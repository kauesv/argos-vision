import discord

from bot_discord.features.queue_admin.application.services import (
    QueueAdminService,
    format_payload_preview,
)
from bot_discord.integrations.discord.choices import build_queue_choices
from bot_discord.integrations.discord.ui.interaction import (
    safe_defer,
    safe_followup_send,
    safe_followup_send_message,
    safe_refresh_view,
    safe_send_message,
)
from domain.models import AIAnalysisBatch

MAX_REPROCESSABLE_BATCHES = 250
BATCH_PAGE_SIZE = 25
BATCH_PREVIEW_SIZE = 8
EMPTY_QUEUE_VALUE = "__no_queue__"
EMPTY_BATCH_VALUE = "__no_batch__"


class QueueSelect(discord.ui.Select["QueueManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione a fila",
            options=[
                discord.SelectOption(
                    label="Nenhuma fila selecionada",
                    value=EMPTY_QUEUE_VALUE,
                    description="Escolha uma fila disponivel abaixo",
                )
            ],
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        self.view.selected_queue_name = None if selected == EMPTY_QUEUE_VALUE else selected
        self.view.selected_batch_id = None
        self.view.batch_page = 0
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class BatchSelect(discord.ui.Select["QueueManagementView"]):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Selecione um batch",
            options=[
                discord.SelectOption(
                    label="Nenhum batch disponivel",
                    value=EMPTY_BATCH_VALUE,
                    description="Escolha uma fila com batches",
                )
            ],
            min_values=1,
            max_values=1,
            disabled=True,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        selected = self.values[0]
        self.view.selected_batch_id = None if selected == EMPTY_BATCH_VALUE else int(selected)
        await safe_refresh_view(
            self.view._interaction_scope,
            interaction,
            self.view,
            embed=await self.view.build_embed(),
        )


class QueueManagementView(discord.ui.View):
    _interaction_scope = "queue.panel"

    def __init__(
        self,
        *,
        author_id: int,
        service: QueueAdminService,
        guild_id: int,
        timeout: float = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.service = service
        self.guild_id = guild_id
        self.selected_queue_name: str | None = None
        self.selected_batch_id: int | None = None
        self.batch_page = 0
        self.batch_pages_count = 1
        self.message: discord.Message | None = None
        self.queue_select = QueueSelect()
        self.batch_select = BatchSelect()
        self.add_item(self.queue_select)
        self.add_item(self.batch_select)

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
        await self.message.edit(embed=await self.build_embed(), view=self)

    def _selected_batch_is_visible(self, batches: list[AIAnalysisBatch]) -> bool:
        return self.selected_batch_id is not None and any(
            batch.id == self.selected_batch_id for batch in batches
        )

    def _page_batches(self, batches: list[AIAnalysisBatch]) -> list[AIAnalysisBatch]:
        if not batches:
            self.batch_page = 0
            self.batch_pages_count = 1
            return []

        self.batch_pages_count = max(1, (len(batches) + BATCH_PAGE_SIZE - 1) // BATCH_PAGE_SIZE)
        self.batch_page = min(self.batch_page, self.batch_pages_count - 1)

        if self._selected_batch_is_visible(batches):
            selected_index = next(
                index for index, batch in enumerate(batches) if batch.id == self.selected_batch_id
            )
            self.batch_page = selected_index // BATCH_PAGE_SIZE

        start = self.batch_page * BATCH_PAGE_SIZE
        return batches[start : start + BATCH_PAGE_SIZE]

    def _sync_queue_select(self, queue_names: tuple[str, ...]) -> None:
        if not queue_names:
            self.queue_select.options = [
                discord.SelectOption(
                    label="Nenhuma fila disponivel",
                    value=EMPTY_QUEUE_VALUE,
                    description="O runtime nao inicializou filas",
                    default=True,
                )
            ]
            self.queue_select.disabled = True
            return

        self.queue_select.disabled = False
        self.queue_select.options = [
            discord.SelectOption(
                label=choice.name,
                value=choice.value,
                default=choice.value == self.selected_queue_name,
            )
            for choice in build_queue_choices()
            if choice.value in queue_names
        ]

    def _sync_batch_select(self, batches: list[AIAnalysisBatch]) -> None:
        page_batches = self._page_batches(batches)
        if not batches:
            self.batch_select.options = [
                discord.SelectOption(
                    label="Nenhum batch disponivel",
                    value=EMPTY_BATCH_VALUE,
                    description="Escolha outra fila ou aguarde processamento",
                    default=True,
                )
            ]
            self.batch_select.disabled = True
            self.previous_batch_page_button.disabled = True
            self.next_batch_page_button.disabled = True
            return

        if not self._selected_batch_is_visible(batches):
            self.selected_batch_id = None

        self.batch_select.disabled = False
        self.previous_batch_page_button.disabled = self.batch_page <= 0
        self.next_batch_page_button.disabled = self.batch_page >= self.batch_pages_count - 1
        self.batch_select.options = [
            discord.SelectOption(
                label=f"Batch {batch.id} | {batch.status}",
                value=str(batch.id),
                description=f"msgs={batch.message_count} canal={batch.channel_id}",
                default=batch.id == self.selected_batch_id,
            )
            for batch in page_batches
        ]

    async def _list_batches(self) -> list[AIAnalysisBatch]:
        if self.selected_queue_name is None:
            return []

        return await self.service.list_reprocessable_batches(
            guild_id=self.guild_id,
            queue_name=self.selected_queue_name,
            limit=MAX_REPROCESSABLE_BATCHES,
        )

    async def build_embed(self) -> discord.Embed:
        self._sync_queue_select(self.service.list_queue_names())
        batches = await self._list_batches()
        self._sync_batch_select(batches)

        page_batches = self._page_batches(batches)
        lines = [
            f"`{batch.id}` `{batch.status}` msgs=`{batch.message_count}` canal=<#{batch.channel_id}>"
            for batch in page_batches[:BATCH_PREVIEW_SIZE]
        ]
        empty_batches_message = (
            "Selecione uma fila para carregar batches reprocessaveis."
            if self.selected_queue_name is None
            else "Nenhum batch com payload disponivel para a fila selecionada."
        )
        embed = discord.Embed(
            title="Painel de filas",
            description="Selecione uma fila e um batch com payload disponivel para inspecionar, reenfileirar ou remover.",
            colour=discord.Colour.dark_teal(),
        )
        embed.add_field(
            name="Fila selecionada",
            value=f"`{self.selected_queue_name}`" if self.selected_queue_name else "Nenhuma fila selecionada.",
            inline=False,
        )
        embed.add_field(
            name="Batch selecionado",
            value=f"`{self.selected_batch_id}`" if self.selected_batch_id else "Nenhum batch selecionado.",
            inline=False,
        )
        embed.add_field(
            name=f"Batches com payload disponivel ({len(batches)})",
            value="\n".join(lines) if lines else empty_batches_message,
            inline=False,
        )
        embed.set_footer(text=f"Pagina {self.batch_page + 1}/{self.batch_pages_count}")
        return embed

    async def send(self, interaction: discord.Interaction) -> None:
        message = await safe_followup_send_message(
            self._interaction_scope,
            interaction,
            embed=await self.build_embed(),
            view=self,
            ephemeral=True,
            wait=True,
        )
        if message is None:
            return
        self.message = message

    @discord.ui.button(label="Atualizar", style=discord.ButtonStyle.primary, row=2)
    async def refresh_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Anterior", style=discord.ButtonStyle.secondary, row=4)
    async def previous_batch_page_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.batch_page = max(0, self.batch_page - 1)
        self.selected_batch_id = None
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Proxima", style=discord.ButtonStyle.secondary, row=4)
    async def next_batch_page_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.batch_page += 1
        self.selected_batch_id = None
        await safe_refresh_view(
            self._interaction_scope,
            interaction,
            self,
            embed=await self.build_embed(),
        )

    @discord.ui.button(label="Mostrar detalhes", style=discord.ButtonStyle.secondary, row=2)
    async def show_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.selected_queue_name is None or self.selected_batch_id is None:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Selecione uma fila e um batch antes de consultar os detalhes.",
                ephemeral=True,
            )
            return
        try:
            details = await self.service.get_batch_details(
                guild_id=self.guild_id,
                queue_name=self.selected_queue_name,
                batch_id=self.selected_batch_id,
            )
            resolved_queue_name = self.service.ensure_queue(self.selected_queue_name)
        except ValueError as exc:
            await safe_send_message(self._interaction_scope, interaction, str(exc), ephemeral=True)
            return

        if details is None:
            await safe_send_message(self._interaction_scope, interaction, "Batch nao encontrado neste servidor.", ephemeral=True)
            return

        batch = details.batch
        job = details.job

        embed = discord.Embed(
            title=f"Batch `{batch.id}`",
            description=f"Fila `{resolved_queue_name}`",
            colour=discord.Colour.blurple(),
        )
        embed.add_field(name="Status", value=batch.status, inline=True)
        embed.add_field(name="Mensagens", value=str(batch.message_count), inline=True)
        embed.add_field(name="Tentativas", value=str(batch.attempt_count), inline=True)
        embed.add_field(name="Canal", value=f"<#{batch.channel_id}>", inline=True)
        embed.add_field(name="Job", value=batch.rq_job_id or "Nao vinculado", inline=False)
        embed.add_field(
            name="Disponibilidade",
            value=(
                f"job_exists={job is not None}\n"
                f"payload_available={job.payload is not None if job is not None else False}\n"
                f"job_status={job.status if job is not None else 'n/a'}"
            ),
            inline=False,
        )
        if job is not None and job.payload is not None:
            embed.add_field(
                name="Payload preview",
                value=f"```json\n{format_payload_preview(job.payload)}\n```"[:1024],
                inline=False,
            )
        await safe_send_message(self._interaction_scope, interaction, embed=embed, ephemeral=True)

    @discord.ui.button(label="Reenfileirar", style=discord.ButtonStyle.success, row=3)
    async def reprocess_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.selected_queue_name is None or self.selected_batch_id is None:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Selecione uma fila e um batch antes de reenfileirar.",
                ephemeral=True,
            )
            return
        if not await safe_defer(self._interaction_scope, interaction, ephemeral=True, thinking=True):
            return

        try:
            resolved_queue_name = self.service.ensure_queue(self.selected_queue_name)
        except ValueError as exc:
            await safe_followup_send(self._interaction_scope, interaction, str(exc), ephemeral=True)
            return

        try:
            result = await self.service.reprocess_batch(
                guild_id=self.guild_id,
                queue_name=resolved_queue_name,
                batch_id=self.selected_batch_id,
            )
        except Exception as exc:
            await safe_followup_send(
                self._interaction_scope,
                interaction,
                f"Falha ao reenfileirar batch `{self.selected_batch_id}`: {exc}",
                ephemeral=True,
            )
            return

        if result is None:
            await safe_followup_send(
                self._interaction_scope,
                interaction,
                "O batch selecionado nao possui job reutilizavel ou o payload original expirou.",
                ephemeral=True,
            )
            return

        self.selected_batch_id = result.new_batch.id
        await self.refresh_message()
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            f"Batch `{result.source_batch.id}` reenfileirado como `{result.new_batch.id}` com job `{result.new_job.id}`.",
            ephemeral=True,
        )

    @discord.ui.button(label="Purgar batch", style=discord.ButtonStyle.danger, row=3)
    async def purge_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if self.selected_queue_name is None or self.selected_batch_id is None:
            await safe_send_message(
                self._interaction_scope,
                interaction,
                "Selecione uma fila e um batch antes de remover.",
                ephemeral=True,
            )
            return
        if not await safe_defer(self._interaction_scope, interaction, ephemeral=True, thinking=True):
            return

        try:
            result = await self.service.purge_batch(
                guild_id=self.guild_id,
                queue_name=self.selected_queue_name,
                batch_id=self.selected_batch_id,
            )
        except ValueError as exc:
            await safe_followup_send(self._interaction_scope, interaction, str(exc), ephemeral=True)
            return
        except Exception as exc:
            await safe_followup_send(
                self._interaction_scope,
                interaction,
                f"Falha ao remover batch ou job relacionado: {exc}",
                ephemeral=True,
            )
            return

        if result is None:
            await safe_followup_send(self._interaction_scope, interaction, "Batch nao encontrado neste servidor.", ephemeral=True)
            return

        self.selected_batch_id = None
        await self.refresh_message()
        await safe_followup_send(
            self._interaction_scope,
            interaction,
            (
                f"Batch `{result.batch.id}` removido do PostgreSQL para a fila `{result.queue_name}`. "
                f"job_found={result.deletion.job_found} job_deleted={result.deletion.job_deleted}."
            ),
            ephemeral=True,
        )
