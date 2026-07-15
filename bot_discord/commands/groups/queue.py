import json

import discord
from discord import app_commands

from bot_discord.views.pagination import PaginatedEmbedView, paginate_lines
from domain.models import AIAnalysisBatch
from infrastructure.queue.registry import build_queue_choices, get_queue_definition
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository

MAX_REPROCESSABLE_BATCHES = 250
MAX_PAYLOAD_PREVIEW_CHARS = 1200
MAX_DISCORD_MESSAGE_CHARS = 1900


def _queue_choices() -> list[app_commands.Choice[str]]:
    return build_queue_choices()


@app_commands.guild_only()
@app_commands.default_permissions(administrator=True)
class QueueAdminGroup(app_commands.Group):
    """Administrative commands for queue operations."""

    def __init__(self, repository: AiAnalysisRepository) -> None:
        super().__init__(name="queue", description="Inspect and manage processing queues")
        self.repository = repository

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild_id is None or permissions is None or not permissions.administrator:
            await interaction.response.send_message(
                "Administrator permission required.",
                ephemeral=True,
            )
            return False
        return True

    async def _defer_ephemeral(self, interaction: discord.Interaction) -> None:
        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True)

    @staticmethod
    def _queue_handler(queue_name: str) -> str:
        return get_queue_definition(queue_name).handler

    @staticmethod
    def _ensure_queue(interaction: discord.Interaction, queue_name: str) -> str:
        get_queue_definition(queue_name)
        if not interaction.client.queue_service.has_queue(queue_name):
            raise ValueError(
                f"Fila `{queue_name}` nao foi inicializada no runtime atual."
            )
        return queue_name

    async def _resolve_batch(
        self,
        interaction: discord.Interaction,
        batch_id: int,
    ) -> AIAnalysisBatch | None:
        batch = await self.repository.batches.get_batch(batch_id)
        if batch is None or batch.guild_id != interaction.guild_id:
            return None
        return batch

    @staticmethod
    def _redact_payload(payload: dict | None) -> dict | None:
        if payload is None:
            return None

        redacted_payload = dict(payload)
        messages = redacted_payload.get("messages")
        if isinstance(messages, list):
            sanitized_messages: list[dict] = []
            for item in messages:
                if not isinstance(item, dict):
                    sanitized_messages.append({"value": "<unsupported_message_payload>"})
                    continue

                sanitized_item = dict(item)
                sanitized_item["content"] = "<redacted>"
                attachments = sanitized_item.get("attachments")
                if isinstance(attachments, list):
                    sanitized_item["attachments"] = [
                        {
                            "id": attachment.get("id"),
                            "filename": attachment.get("filename"),
                            "content_type": attachment.get("content_type"),
                            "size": attachment.get("size"),
                            "url": "<redacted>",
                            "proxy_url": "<redacted>",
                        }
                        if isinstance(attachment, dict)
                        else {"value": "<unsupported_attachment_payload>"}
                        for attachment in attachments
                    ]
                sanitized_messages.append(sanitized_item)
            redacted_payload["messages"] = sanitized_messages

        return redacted_payload

    @staticmethod
    def _format_payload_preview(payload: dict | None) -> str:
        rendered = json.dumps(
            QueueAdminGroup._redact_payload(payload),
            ensure_ascii=False,
            indent=2,
        )
        if len(rendered) <= MAX_PAYLOAD_PREVIEW_CHARS:
            return rendered

        return rendered[:MAX_PAYLOAD_PREVIEW_CHARS] + "\n...<payload_truncated>"

    @staticmethod
    def _truncate_discord_message(content: str) -> str:
        if len(content) <= MAX_DISCORD_MESSAGE_CHARS:
            return content
        return content[: MAX_DISCORD_MESSAGE_CHARS - len("\n...<message_truncated>")] + "\n...<message_truncated>"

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
        await self._defer_ephemeral(interaction)

        try:
            resolved_queue_name = self._ensure_queue(interaction, queue_name.value)
        except ValueError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return

        batches = await self.repository.batches.list_batches_for_guild(
            interaction.guild_id,
            limit=MAX_REPROCESSABLE_BATCHES,
        )
        lines: list[str] = []

        for batch in batches:
            if not batch.rq_job_id:
                continue
            job = await interaction.client.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )
            if job is None or job.payload is None or job.origin != resolved_queue_name:
                continue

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
            await interaction.followup.send(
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
        await self._defer_ephemeral(interaction)

        try:
            resolved_queue_name = self._ensure_queue(interaction, queue_name.value)
        except ValueError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return

        batch = await self._resolve_batch(interaction, batch_id)
        if batch is None:
            await interaction.followup.send(
                f"Batch `{batch_id}` nao encontrado neste servidor.",
                ephemeral=True,
            )
            return

        job = None
        if batch.rq_job_id:
            job = await interaction.client.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )

        data = {
            "queue_name": resolved_queue_name,
            "batch_id": batch.id,
            "guild_id": batch.guild_id,
            "channel_id": batch.channel_id,
            "batch_queue_name": batch.queue_name,
            "source_batch_id": batch.source_batch_id,
            "message_count": batch.message_count,
            "status": batch.status,
            "trigger_type": batch.trigger_type,
            "attempt_count": batch.attempt_count,
            "rq_job_id": batch.rq_job_id,
            "start_message_at": batch.start_message_at.isoformat() if batch.start_message_at else None,
            "end_message_at": batch.end_message_at.isoformat() if batch.end_message_at else None,
            "error_type": batch.error_type,
            "error_message": batch.error_message,
            "created_at": batch.created_at.isoformat() if batch.created_at else None,
            "processing_started_at": (
                batch.processing_started_at.isoformat() if batch.processing_started_at else None
            ),
            "finished_at": batch.finished_at.isoformat() if batch.finished_at else None,
            "processed_at": batch.processed_at.isoformat() if batch.processed_at else None,
            "job_exists": job is not None,
            "payload_available": job.payload is not None if job is not None else False,
            "job_status": job.status if job is not None else None,
            "job_origin": job.origin if job is not None else None,
        }
        if show_payload:
            data["payload_preview"] = self._format_payload_preview(
                job.payload if job is not None else None
            )
            data["payload_preview_redacted"] = True
            data["payload_preview_truncated"] = (
                job is not None
                and job.payload is not None
                and len(
                    json.dumps(
                        self._redact_payload(job.payload),
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                > MAX_PAYLOAD_PREVIEW_CHARS
            )

        response = f"```json\n{json.dumps(data, ensure_ascii=False, indent=2)}\n```"
        await interaction.followup.send(
            self._truncate_discord_message(response),
            ephemeral=True,
        )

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
        await self._defer_ephemeral(interaction)

        try:
            resolved_queue_name = self._ensure_queue(interaction, queue_name.value)
            handler = self._queue_handler(resolved_queue_name)
        except ValueError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return

        source_batch = await self._resolve_batch(interaction, batch_id)
        if source_batch is None:
            await interaction.followup.send(
                f"Batch `{batch_id}` nao encontrado neste servidor.",
                ephemeral=True,
            )
            return

        if not source_batch.rq_job_id:
            await interaction.followup.send(
                f"Batch `{batch_id}` nao possui rq_job_id.",
                ephemeral=True,
            )
            return

        source_job = await interaction.client.queue_service.fetch_job_snapshot(
            resolved_queue_name,
            source_batch.rq_job_id,
        )
        if (
            source_job is None
            or source_job.payload is None
            or source_job.origin != resolved_queue_name
        ):
            await interaction.followup.send(
                "O payload original nao esta mais disponivel no Redis/RQ para este batch/fila.",
                ephemeral=True,
            )
            return

        new_batch = await self.repository.batches.create_batch(
            AIAnalysisBatch(
                guild_id=source_batch.guild_id,
                channel_id=source_batch.channel_id,
                queue_name=resolved_queue_name,
                source_batch_id=source_batch.id,
                start_message_at=source_batch.start_message_at,
                end_message_at=source_batch.end_message_at,
                message_count=source_batch.message_count,
                status="pending",
                trigger_type="manual_reprocess",
            )
        )

        try:
            new_job = await interaction.client.queue_service.enqueue(
                resolved_queue_name,
                handler,
                new_batch.id,
                source_job.payload,
            )
        except Exception as exc:
            await self.repository.batches.mark_batch_failed(new_batch.id, str(exc))
            await interaction.followup.send(
                f"Falha ao reenfileirar batch `{batch_id}` na fila `{resolved_queue_name}`: {exc}",
                ephemeral=True,
            )
            return

        await self.repository.batches.set_batch_job_id(new_batch.id, new_job.id)
        await interaction.followup.send(
            (
                f"Batch `{batch_id}` reenfileirado na fila `{resolved_queue_name}` "
                f"como batch `{new_batch.id}` e job `{new_job.id}`."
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
        await self._defer_ephemeral(interaction)

        try:
            resolved_queue_name = self._ensure_queue(interaction, queue_name.value)
        except ValueError as exc:
            await interaction.followup.send(str(exc), ephemeral=True)
            return

        batch = await self._resolve_batch(interaction, batch_id)
        if batch is None:
            await interaction.followup.send(
                f"Batch `{batch_id}` nao encontrado neste servidor.",
                ephemeral=True,
            )
            return

        job_found = False
        deleted_job = False
        if batch.rq_job_id:
            job = await interaction.client.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )
            if job is not None and job.origin == resolved_queue_name:
                try:
                    deletion = await interaction.client.queue_service.delete_job(
                        resolved_queue_name,
                        batch.rq_job_id,
                    )
                    job_found = deletion.job_found
                    deleted_job = deletion.job_deleted
                except Exception as exc:
                    await interaction.followup.send(
                        f"Falha ao remover o job `{batch.rq_job_id}` do Redis/RQ: {exc}",
                        ephemeral=True,
                    )
                    return

        await self.repository.batches.delete_batch(batch.id)
        await interaction.followup.send(
            (
                f"Batch `{batch.id}` removido do PostgreSQL para a fila `{resolved_queue_name}`. "
                f"job_found={job_found} job_deleted={deleted_job} "
                f"(job_found=false: job ausente/expirado; job_deleted=false: nada para remover no Redis)."
            ),
            ephemeral=True,
        )
