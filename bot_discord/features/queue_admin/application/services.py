import json
from dataclasses import dataclass
from typing import Any

from domain.models import AIAnalysisBatch, Guild
from infrastructure.queue.registry import get_queue_definition
from infrastructure.queue.service import EnqueuedJob, JobDeletionResult, JobSnapshot, QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.ai_analysis_logging import AIAnalysisLogService

MAX_PAYLOAD_PREVIEW_CHARS = 900


@dataclass(frozen=True, slots=True)
class BatchJobDetails:
    batch: AIAnalysisBatch
    job: JobSnapshot | None
    queue_name: str


@dataclass(frozen=True, slots=True)
class ReprocessBatchResult:
    source_batch: AIAnalysisBatch
    new_batch: AIAnalysisBatch
    new_job: EnqueuedJob
    queue_name: str


@dataclass(frozen=True, slots=True)
class PurgeBatchResult:
    batch: AIAnalysisBatch
    deletion: JobDeletionResult
    queue_name: str


class QueueAdminService:
    def __init__(
        self,
        repository: AiAnalysisRepository,
        queue_service: QueueService,
        log_service: AIAnalysisLogService | None = None,
    ) -> None:
        self.repository = repository
        self.queue_service = queue_service
        self.log_service = log_service

    def list_queue_names(self) -> tuple[str, ...]:
        return self.queue_service.list_queue_names()

    async def ensure_discord_guild(self, guild: Any) -> Guild:
        from bot_discord.integrations.discord.sync.guild_sync import ensure_guild_exists

        return await ensure_guild_exists(self.repository, guild)

    def ensure_queue(self, queue_name: str) -> str:
        get_queue_definition(queue_name)
        if not self.queue_service.has_queue(queue_name):
            raise ValueError(f"Fila `{queue_name}` nao foi inicializada no runtime atual.")
        return queue_name

    def queue_handler(self, queue_name: str) -> str:
        return get_queue_definition(queue_name).handler

    async def resolve_batch(
        self,
        *,
        guild_id: int,
        batch_id: int,
    ) -> AIAnalysisBatch | None:
        batch = await self.repository.batches.get_batch(batch_id)
        if batch is None or batch.guild_id != guild_id:
            return None
        return batch

    async def list_batches(
        self,
        *,
        guild_id: int,
        limit: int,
        queue_name: str | None = None,
    ) -> list[AIAnalysisBatch]:
        batches = await self.repository.batches.list_batches_for_guild(
            guild_id,
            limit=limit,
        )
        if queue_name is None:
            return batches
        return [batch for batch in batches if batch.queue_name == queue_name]

    async def list_reprocessable_batches(
        self,
        *,
        guild_id: int,
        queue_name: str,
        limit: int,
    ) -> list[AIAnalysisBatch]:
        resolved_queue_name = self.ensure_queue(queue_name)
        batches = await self.list_batches(guild_id=guild_id, limit=limit)
        reprocessable_batches: list[AIAnalysisBatch] = []

        for batch in batches:
            if not batch.rq_job_id:
                continue
            job = await self.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )
            if job is None or job.payload is None or job.origin != resolved_queue_name:
                continue
            reprocessable_batches.append(batch)

        return reprocessable_batches

    async def get_batch_details(
        self,
        *,
        guild_id: int,
        queue_name: str,
        batch_id: int,
    ) -> BatchJobDetails | None:
        resolved_queue_name = self.ensure_queue(queue_name)
        batch = await self.resolve_batch(guild_id=guild_id, batch_id=batch_id)
        if batch is None:
            return None

        job = None
        if batch.rq_job_id:
            job = await self.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )

        return BatchJobDetails(
            batch=batch,
            job=job,
            queue_name=resolved_queue_name,
        )

    async def reprocess_batch(
        self,
        *,
        guild_id: int,
        queue_name: str,
        batch_id: int,
    ) -> ReprocessBatchResult | None:
        resolved_queue_name = self.ensure_queue(queue_name)
        source_batch = await self.resolve_batch(guild_id=guild_id, batch_id=batch_id)
        if source_batch is None or not source_batch.rq_job_id:
            return None

        source_job = await self.queue_service.fetch_job_snapshot(
            resolved_queue_name,
            source_batch.rq_job_id,
        )
        if (
            source_job is None
            or source_job.payload is None
            or source_job.origin != resolved_queue_name
        ):
            return None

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
        if self.log_service is not None:
            await self.log_service.batch_created(new_batch)

        try:
            new_job = await self.queue_service.enqueue(
                resolved_queue_name,
                self.queue_handler(resolved_queue_name),
                new_batch.id,
                source_job.payload,
            )
        except Exception as exc:
            await self.repository.batches.mark_batch_failed(
                new_batch.id,
                str(exc),
                error_type=type(exc).__name__,
            )
            if self.log_service is not None:
                failed_batch = await self.repository.batches.get_batch(new_batch.id or 0)
                await self.log_service.batch_failed(
                    failed_batch or new_batch,
                    batch_id=new_batch.id or 0,
                    guild_id=new_batch.guild_id,
                    channel_id=new_batch.channel_id,
                    error=exc,
                )
            raise

        await self.repository.batches.set_batch_job_id(new_batch.id, new_job.id)
        new_batch.rq_job_id = new_job.id
        if self.log_service is not None:
            await self.log_service.batch_queued(new_batch, job_id=new_job.id)
        return ReprocessBatchResult(
            source_batch=source_batch,
            new_batch=new_batch,
            new_job=new_job,
            queue_name=resolved_queue_name,
        )

    async def purge_batch(
        self,
        *,
        guild_id: int,
        queue_name: str,
        batch_id: int,
    ) -> PurgeBatchResult | None:
        resolved_queue_name = self.ensure_queue(queue_name)
        batch = await self.resolve_batch(guild_id=guild_id, batch_id=batch_id)
        if batch is None:
            return None

        deletion = JobDeletionResult(job_found=False, job_deleted=False)
        if batch.rq_job_id:
            job = await self.queue_service.fetch_job_snapshot(
                resolved_queue_name,
                batch.rq_job_id,
            )
            if job is not None and job.origin == resolved_queue_name:
                deletion = await self.queue_service.delete_job(
                    resolved_queue_name,
                    batch.rq_job_id,
                )

        await self.repository.batches.delete_batch(batch.id)
        return PurgeBatchResult(
            batch=batch,
            deletion=deletion,
            queue_name=resolved_queue_name,
        )


def redact_payload(payload: dict | None) -> dict | None:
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


def format_payload_preview(payload: dict | None) -> str:
    rendered = json.dumps(
        redact_payload(payload),
        ensure_ascii=False,
        indent=2,
    )
    if len(rendered) <= MAX_PAYLOAD_PREVIEW_CHARS:
        return rendered

    return rendered[:MAX_PAYLOAD_PREVIEW_CHARS] + "\n...<payload_truncated>"
