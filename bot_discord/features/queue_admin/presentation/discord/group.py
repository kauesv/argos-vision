import discord
from discord import app_commands
from discord.ext import commands

from bot_discord.features.queue_admin.application.services import (
    QueueAdminService,
    format_payload_preview,
)
from bot_discord.features.queue_admin.presentation.discord.views.panel import (
    QueueManagementView,
)
from bot_discord.integrations.discord.choices import build_queue_choices
from bot_discord.integrations.discord.ui.admin_group import BaseAdminGroup
from bot_discord.integrations.discord.ui.pagination import (
    PaginatedEmbedView,
    paginate_lines,
)

MAX_REPROCESSABLE_BATCHES = 250


def _queue_choices() -> list[app_commands.Choice[str]]:
    return build_queue_choices()


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class QueueAdminGroup(BaseAdminGroup):
    """Administrative commands for queue operations."""

    def __init__(self, service: QueueAdminService) -> None:
        super().__init__(
            name="queue",
            description="Inspect and manage processing queues",
            log_scope="queue",
        )
        self.service = service
        for command_name in (
            "list_reprocessable",
            "show",
            "reprocess",
            "purge",
        ):
            self.remove_command(command_name)

    @app_commands.command(
        name="panel",
        description="Abrir painel guiado para inspeção e ações da fila.",
    )
    async def panel(self, interaction: discord.Interaction) -> None:
        if not await self._defer_ephemeral(interaction):
            return
        if interaction.guild is None:
            await self._safe_followup_send(interaction, 
                "Este comando precisa ser executado dentro de um servidor.",
                ephemeral=True,
            )
            return

        await self.service.ensure_discord_guild(interaction.guild)
        view = QueueManagementView(
            author_id=interaction.user.id,
            service=self.service,
            guild_id=interaction.guild_id,
        )
        await view.send(interaction)

    @app_commands.command(
        name="list_reprocessable",
        description="Lista batches reprocessaveis para uma fila.",
    )
    @app_commands.choices(queue_name=_queue_choices())
    async def list_reprocessable(
        self,
        interaction: discord.Interaction,
        queue_name: app_commands.Choice[str],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return

        try:
            batches = await self.service.list_reprocessable_batches(
                guild_id=interaction.guild_id,
                queue_name=queue_name.value,
                limit=MAX_REPROCESSABLE_BATCHES,
            )
            resolved_queue_name = self.service.ensure_queue(queue_name.value)
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        lines: list[str] = []

        for batch in batches:
            lines.append(
                f"Batch ID=`{batch.id}` "
                f"status=`{batch.status}` "
                f"msgs=`{batch.message_count}` "
                f"job=`{batch.rq_job_id}`"
            )

            # lines.append(
            #     f"{batch.id}. status=`{batch.status}` msgs={batch.message_count} job=`{batch.rq_job_id}`"
            # )

        if not lines:
            await self._safe_followup_send(interaction, 
                f"Nenhum batch reprocessavel encontrado para a fila `{resolved_queue_name}` neste servidor.",
                ephemeral=True,
            )
            return

        view = PaginatedEmbedView(
            author_id=interaction.user.id,
            pages=paginate_lines(
                title=f"Batches reprocessaveis da fila `{resolved_queue_name}`",
                lines=lines,
                empty_message="Nenhum batch reprocessavel.",
            ),
        )
        await view.send(interaction, ephemeral=True)

    @app_commands.command(
        name="show",
        description="Mostra metadados do batch e disponibilidade do payload para uma fila.",
    )
    @app_commands.choices(queue_name=_queue_choices())
    async def show(
        self,
        interaction: discord.Interaction,
        queue_name: app_commands.Choice[str],
        batch_id: app_commands.Range[int, 1, 999999999],
        show_payload: bool = False,
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return

        try:
            details = await self.service.get_batch_details(
                guild_id=interaction.guild_id,
                queue_name=queue_name.value,
                batch_id=batch_id,
            )
            resolved_queue_name = self.service.ensure_queue(queue_name.value)
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        if details is None:
            await self._safe_followup_send(interaction, 
                f"Batch `{batch_id}` nao encontrado neste servidor.",
                ephemeral=True,
            )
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
        embed.add_field(name="Trigger", value=batch.trigger_type, inline=True)
        embed.add_field(name="RQ Job", value=batch.rq_job_id or "Nao vinculado", inline=False)
        embed.add_field(
            name="Job na fila",
            value=(
                f"Existe: {'sim' if job is not None else 'nao'}\n"
                f"Payload: {'sim' if job is not None and job.payload is not None else 'nao'}\n"
                f"Status: {job.status if job is not None else 'n/a'}"
            ),
            inline=False,
        )
        embed.add_field(
            name="Janela processada",
            value=(
                f"inicio={batch.start_message_at.isoformat() if batch.start_message_at else '-'}\n"
                f"fim={batch.end_message_at.isoformat() if batch.end_message_at else '-'}"
            ),
            inline=False,
        )
        embed.add_field(
            name="Timestamps",
            value=(
                f"criado={batch.created_at.isoformat() if batch.created_at else '-'}\n"
                f"processando={batch.processing_started_at.isoformat() if batch.processing_started_at else '-'}\n"
                f"finalizado={batch.finished_at.isoformat() if batch.finished_at else '-'}\n"
                f"processado={batch.processed_at.isoformat() if batch.processed_at else '-'}"
            ),
            inline=False,
        )
        if batch.error_type or batch.error_message:
            embed.add_field(
                name="Erro",
                value=(
                    f"tipo={batch.error_type or '-'}\n"
                    f"mensagem={batch.error_message or '-'}"
                )[:1024],
                inline=False,
            )
        if show_payload:
            payload_preview = format_payload_preview(job.payload if job is not None else None)
            embed.add_field(
                name="Payload preview",
                value=f"```json\n{payload_preview}\n```"[:1024],
                inline=False,
            )

        await self._safe_followup_send(interaction, embed=embed, ephemeral=True)

    @app_commands.command(
        name="reprocess",
        description="Cria um novo batch e reenfileira o payload original em uma fila.",
    )
    @app_commands.choices(queue_name=_queue_choices())
    async def reprocess(
        self,
        interaction: discord.Interaction,
        queue_name: app_commands.Choice[str],
        batch_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return

        try:
            resolved_queue_name = self.service.ensure_queue(queue_name.value)
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return

        try:
            result = await self.service.reprocess_batch(
                guild_id=interaction.guild_id,
                queue_name=resolved_queue_name,
                batch_id=batch_id,
            )
        except Exception as exc:
            await self._safe_followup_send(interaction, 
                f"Falha ao reenfileirar batch `{batch_id}` na fila `{resolved_queue_name}`: {exc}",
                ephemeral=True,
            )
            return

        if result is None:
            await self._safe_followup_send(interaction, 
                "O batch nao existe, nao possui rq_job_id ou o payload original nao esta mais disponivel no Redis/RQ.",
                ephemeral=True,
            )
            return

        await self._safe_followup_send(interaction, 
            (
                f"Batch `{batch_id}` reenfileirado na fila `{resolved_queue_name}` "
                f"como batch `{result.new_batch.id}` e job `{result.new_job.id}`."
            ),
            ephemeral=True,
        )

    @app_commands.command(
        name="purge",
        description="Remove o batch do PostgreSQL e tenta apagar tambem o job correspondente da fila.",
    )
    @app_commands.choices(queue_name=_queue_choices())
    async def purge(
        self,
        interaction: discord.Interaction,
        queue_name: app_commands.Choice[str],
        batch_id: app_commands.Range[int, 1, 999999999],
    ) -> None:
        if not await self._defer_ephemeral(interaction):
            return

        try:
            result = await self.service.purge_batch(
                guild_id=interaction.guild_id,
                queue_name=queue_name.value,
                batch_id=batch_id,
            )
        except ValueError as exc:
            await self._safe_followup_send(interaction, str(exc), ephemeral=True)
            return
        except Exception as exc:
            await self._safe_followup_send(interaction, 
                f"Falha ao remover batch `{batch_id}` ou job relacionado: {exc}",
                ephemeral=True,
            )
            return

        if result is None:
            await self._safe_followup_send(interaction, 
                f"Batch `{batch_id}` nao encontrado neste servidor.",
                ephemeral=True,
            )
            return

        await self._safe_followup_send(interaction, 
            (
                f"Batch `{result.batch.id}` removido do PostgreSQL para a fila `{result.queue_name}`. "
                f"job_found={result.deletion.job_found} job_deleted={result.deletion.job_deleted} "
                f"(job_found=false: job ausente/expirado; job_deleted=false: nada para remover no Redis)."
            ),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    from bot_discord.integrations.discord.log_clients import BotDiscordLogClient
    from services.ai_analysis_logging import AIAnalysisLogService

    bot.tree.add_command(
        QueueAdminGroup(
            QueueAdminService(
                bot.dependencies.repository,
                bot.dependencies.queue_service,
                AIAnalysisLogService(
                    bot.dependencies.repository,
                    BotDiscordLogClient(bot),
                ),
            )
        )
    )
