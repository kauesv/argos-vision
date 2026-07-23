import asyncio
import logging
from datetime import UTC, datetime, timedelta

from config import Settings
from database.connection import Database
from domain.models import AIAnalysisBatch
from bot_discord.integrations.discord.log_clients import RestDiscordLogClient
from bot_discord.integrations.discord.rest.action_executor import DiscordActionExecutor
from infrastructure.queue.registry import get_queue_definition_by_handler
from infrastructure.queue.service import QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.ai_analysis_logging import AIAnalysisLogService, LogEmbedField

WORKER_HANDLER = "workers.ai_analysis_jobs.process_ai_analysis_batch"
INTERRUPTED_BATCH_MARGIN_SECONDS = 60
INTERRUPTED_BATCH_SCAN_LIMIT = 50
ACTIVE_RQ_STATUSES = {"queued", "deferred", "scheduled"}


async def recover_interrupted_ai_analysis_batches(
    *,
    settings: Settings,
    queue_service: QueueService,
) -> None:
    queue_definition = get_queue_definition_by_handler(WORKER_HANDLER)
    job_timeout = queue_service.job_timeout_seconds
    cutoff = datetime.now(UTC) - timedelta(
        seconds=job_timeout + INTERRUPTED_BATCH_MARGIN_SECONDS
    )

    async with Database(settings.database_url) as database, DiscordActionExecutor(
        settings.discord_token
    ) as discord_executor:
        repository = AiAnalysisRepository.build(database)
        log_service = AIAnalysisLogService(
            repository,
            RestDiscordLogClient(discord_executor),
        )
        batches = await repository.batches.list_processing_batches_started_before(
            cutoff,
            queue_name=queue_definition.queue_name,
            limit=INTERRUPTED_BATCH_SCAN_LIMIT,
        )

        for batch in batches:
            if batch.id is None:
                continue

            queue_name = batch.queue_name
            if queue_name is None or batch.rq_job_id is None:
                await _mark_interrupted_batch_failed(
                    repository,
                    log_service=log_service,
                    batch_id=batch.id,
                    guild_id=batch.guild_id,
                    channel_id=batch.channel_id,
                    reason="missing queue/job metadata",
                )
                continue

            try:
                snapshot = await queue_service.fetch_job_snapshot(
                    queue_name,
                    batch.rq_job_id,
                )
            except Exception as exc:
                await log_service.failure(
                    guild_id=batch.guild_id,
                    title="Falha ao consultar job da fila",
                    description="O recovery nao conseguiu consultar o job RQ de um batch em processing.",
                    fields=[
                        LogEmbedField("Batch", str(batch.id)),
                        LogEmbedField("Canal", f"<#{batch.channel_id}>"),
                        LogEmbedField("Fila", queue_name),
                        LogEmbedField("RQ Job", batch.rq_job_id),
                        LogEmbedField("Erro", type(exc).__name__),
                        LogEmbedField("Mensagem", str(exc), inline=False),
                    ],
                )
                logging.warning(
                    "[ai_analysis_worker] nao foi possivel consultar job de batch em processing "
                    "batch=%s queue=%s job=%s: %s",
                    batch.id,
                    queue_name,
                    batch.rq_job_id,
                    exc,
                )
                continue

            if snapshot is not None and snapshot.status in ACTIVE_RQ_STATUSES:
                continue

            if snapshot is None:
                await _mark_interrupted_batch_failed(
                    repository,
                    log_service=log_service,
                    batch_id=batch.id,
                    guild_id=batch.guild_id,
                    channel_id=batch.channel_id,
                    reason="rq job missing",
                )
                continue

            reason = f"rq job status={snapshot.status}"
            if snapshot.payload is None:
                await _mark_interrupted_batch_failed(
                    repository,
                    log_service=log_service,
                    batch_id=batch.id,
                    guild_id=batch.guild_id,
                    channel_id=batch.channel_id,
                    reason=f"{reason}; payload unavailable",
                )
                continue

            await _retry_interrupted_batch(
                repository=repository,
                log_service=log_service,
                queue_service=queue_service,
                source_batch=batch,
                payload=snapshot.payload,
                reason=reason,
            )


async def _retry_interrupted_batch(
    *,
    repository: AiAnalysisRepository,
    log_service: AIAnalysisLogService,
    queue_service: QueueService,
    source_batch: AIAnalysisBatch,
    payload: dict[str, object],
    reason: str,
) -> None:
    if source_batch.id is None:
        return

    queue_definition = get_queue_definition_by_handler(WORKER_HANDLER)
    messages = payload.get("messages", [])
    message_count = len(messages) if isinstance(messages, list) else source_batch.message_count
    retry_batch = await repository.batches.create_batch(
        AIAnalysisBatch(
            guild_id=source_batch.guild_id,
            channel_id=source_batch.channel_id,
            queue_name=queue_definition.queue_name,
            source_batch_id=source_batch.id,
            start_message_at=source_batch.start_message_at,
            end_message_at=source_batch.end_message_at,
            message_count=message_count,
            status="pending",
            trigger_type="retry",
        )
    )
    if retry_batch.id is None:
        raise LookupError("Retry batch was persisted without an id.")
    await log_service.batch_created(retry_batch)

    try:
        job = await queue_service.enqueue(
            queue_definition.queue_name,
            queue_definition.handler,
            retry_batch.id,
            payload,
        )
    except Exception as exc:
        await repository.batches.mark_batch_failed(
            retry_batch.id,
            str(exc),
            error_type=type(exc).__name__,
        )
        failed_retry_batch = await repository.batches.get_batch(retry_batch.id)
        await log_service.batch_failed(
            failed_retry_batch or retry_batch,
            batch_id=retry_batch.id,
            guild_id=retry_batch.guild_id,
            channel_id=retry_batch.channel_id,
            error=exc,
        )
        await _mark_interrupted_batch_failed(
            repository,
            log_service=log_service,
            batch_id=source_batch.id,
            guild_id=source_batch.guild_id,
            channel_id=source_batch.channel_id,
            reason=f"{reason}; retry enqueue failed: {exc}",
        )
        logging.exception(
            "[ai_analysis_worker] falha ao reenfileirar batch interrompido "
            "source_batch=%s retry_batch=%s guild=%s channel=%s: %s",
            source_batch.id,
            retry_batch.id,
            source_batch.guild_id,
            source_batch.channel_id,
            exc,
        )
        return

    await repository.batches.set_batch_job_id(retry_batch.id, job.id)
    retry_batch.rq_job_id = job.id
    await log_service.batch_queued(
        retry_batch,
        job_id=job.id,
    )
    await _mark_interrupted_batch_failed(
        repository,
        log_service=log_service,
        batch_id=source_batch.id,
        guild_id=source_batch.guild_id,
        channel_id=source_batch.channel_id,
        reason=f"{reason}; retry batch={retry_batch.id}",
    )
    logging.warning(
        "[ai_analysis_worker] batch interrompido reenfileirado "
        "source_batch=%s retry_batch=%s guild=%s channel=%s job=%s reason=%s",
        source_batch.id,
        retry_batch.id,
        source_batch.guild_id,
        source_batch.channel_id,
        job.id,
        reason,
    )


async def _mark_interrupted_batch_failed(
    repository: AiAnalysisRepository,
    *,
    log_service: AIAnalysisLogService,
    batch_id: int,
    guild_id: int,
    channel_id: int,
    reason: str,
) -> None:
    await repository.batches.mark_batch_failed(
        batch_id,
        f"Worker/container interrupted while processing. Cause: {reason}.",
        error_type="InterruptedBatch",
    )
    batch = await repository.batches.get_batch(batch_id)
    await log_service.batch_failed(
        batch,
        batch_id=batch_id,
        guild_id=guild_id,
        channel_id=channel_id,
        error=f"Worker/container interrupted while processing. Cause: {reason}.",
    )
    await log_service.failure(
        guild_id=guild_id,
        title="Batch interrompido",
        description="Um batch ficou em processing e foi tratado pelo recovery.",
        fields=[
            LogEmbedField("Batch", str(batch_id)),
            LogEmbedField("Canal", f"<#{channel_id}>"),
            LogEmbedField("Motivo", reason, inline=False),
        ],
    )
    logging.warning(
        "[ai_analysis_worker] batch interrompido marcado como falhado "
        "batch=%s guild=%s channel=%s reason=%s",
        batch_id,
        guild_id,
        channel_id,
        reason,
    )


def recover_interrupted_ai_analysis_batches_sync(
    *,
    settings: Settings,
    queue_service: QueueService,
) -> None:
    asyncio.run(
        recover_interrupted_ai_analysis_batches(
            settings=settings,
            queue_service=queue_service,
        )
    )
