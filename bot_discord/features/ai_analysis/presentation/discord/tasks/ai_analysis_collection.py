"""Discord runtime task for scheduled AI analysis collection."""

import logging
from datetime import UTC, datetime

import discord
from discord.ext import commands, tasks

from bot_discord.integrations.discord.log_clients import BotDiscordLogClient
from bot_discord.integrations.discord.permissions import (
    format_permission_list,
    missing_watched_channel_permissions,
)
from bot_discord.features.ai_analysis.application.services import AIAnalysisSetupService
from domain.models import AIAnalysisBatch, AIAnalysisChannelConfig
from infrastructure.queue.registry import get_queue_definition_by_handler
from infrastructure.queue.service import QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.ai_analysis_logging import AIAnalysisLogService, LogEmbedField

WORKER_HANDLER = "workers.ai_analysis_jobs.process_ai_analysis_batch"
TRANSIENT_DISCORD_HTTP_STATUSES = {500, 502, 503, 504, 522, 523, 524}


async def _resolve_channel(
    bot: commands.Bot,
    config: AIAnalysisChannelConfig,
) -> discord.TextChannel | discord.Thread | None:
    channel = bot.get_channel(config.channel_id)
    if isinstance(channel, (discord.TextChannel, discord.Thread)):
        return channel

    guild = bot.get_guild(config.guild_id)
    if guild is not None:
        fetched_channel = guild.get_channel_or_thread(config.channel_id)
        if isinstance(fetched_channel, (discord.TextChannel, discord.Thread)):
            return fetched_channel

    return None


async def _collect_messages(
    channel: discord.TextChannel | discord.Thread,
    last_message_at: datetime | None,
) -> tuple[list[discord.Message], datetime | None]:
    history_kwargs: dict[str, object] = {
        "oldest_first": True,
        "limit": None,
    }
    if last_message_at is not None:
        history_kwargs["after"] = last_message_at

    messages: list[discord.Message] = []
    bot_count = 0
    webhook_count = 0
    async for message in channel.history(**history_kwargs):
        if message.author.bot:
            bot_count += 1
            continue
        if message.webhook_id is not None:
            webhook_count += 1
            continue
        messages.append(message)

    logging.info(
        "[ai_analysis] coleta lida guild=%s channel=%s mensagens=%s bots=%s webhooks=%s",
        channel.guild.id,
        channel.id,
        len(messages),
        bot_count,
        webhook_count,
    )
    if messages:
        return messages, messages[-1].created_at
    return messages, None


async def _disable_channel_config(
    repository: AiAnalysisRepository,
    log_service: AIAnalysisLogService,
    config: AIAnalysisChannelConfig,
    *,
    reason: str,
) -> None:
    await repository.channels.soft_delete_channel_config(
        config.guild_id,
        config.channel_id,
    )
    logging.warning(
        "AI analysis disabled for guild %s channel %s: %s.",
        config.guild_id,
        config.channel_id,
        reason,
    )
    await log_service.failure(
        guild_id=config.guild_id,
        title="Canal de analise desativado",
        description="Um canal monitorado foi desativado automaticamente.",
        fields=[
            LogEmbedField("Canal", f"<#{config.channel_id}>"),
            LogEmbedField("Motivo", reason, inline=False),
        ],
    )


def _is_transient_discord_http_error(exc: discord.HTTPException) -> bool:
    status = getattr(exc, "status", None)
    return isinstance(exc, discord.DiscordServerError) or status in TRANSIENT_DISCORD_HTTP_STATUSES


def _serialize_attachment(attachment: discord.Attachment) -> dict[str, object]:
    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "url": attachment.url,
        "size": attachment.size,
        "content_type": attachment.content_type,
        "proxy_url": attachment.proxy_url,
    }


def _serialize_reaction(reaction: discord.Reaction) -> dict[str, object]:
    return {
        "emoji": str(reaction.emoji),
        "count": reaction.count,
        "me": reaction.me,
    }


def _serialize_message(message: discord.Message) -> dict[str, object]:
    return {
        "id": message.id,
        "author_id": message.author.id,
        "author": str(message.author),
        "content": message.content,
        "tts": message.tts,
        "embeds": len(message.embeds),
        "attachments": [
            _serialize_attachment(attachment) for attachment in message.attachments
        ],
        "reactions": [_serialize_reaction(reaction) for reaction in message.reactions],
        "created_at": message.created_at.isoformat(),
        "edited_at": message.edited_at.isoformat() if message.edited_at else None,
        "jump_url": message.jump_url,
    }


def _build_batch_payload(
    config: AIAnalysisChannelConfig,
    messages: list[discord.Message],
) -> dict[str, object]:
    return {
        "guild_id": config.guild_id,
        "channel_id": config.channel_id,
        "collection_minutes": config.collection_minutes,
        "last_message_at": (
            config.last_message_at.isoformat() if config.last_message_at else None
        ),
        "collected_count": len(messages),
        "messages": [_serialize_message(message) for message in messages],
    }


class AIAnalysisCollectionTask(commands.Cog):
    def __init__(
        self,
        bot: commands.Bot,
        repository: AiAnalysisRepository,
        queue_service: QueueService,
    ) -> None:
        self.bot = bot
        self.repository = repository
        self.queue_service = queue_service
        self.log_service = AIAnalysisLogService(repository, BotDiscordLogClient(bot))
        self.ai_analysis_collection_loop.start()

    def cog_unload(self) -> None:
        self.ai_analysis_collection_loop.cancel()

    @tasks.loop(minutes=1)
    async def ai_analysis_collection_loop(self) -> None:
        bot = self.bot
        now = datetime.now(UTC)
        configs = await self.repository.channels.list_channel_configs()
        setup_service = AIAnalysisSetupService(self.repository)
        readiness_by_guild: dict[int, bool] = {}

        for config in configs:
            is_ready = readiness_by_guild.get(config.guild_id)
            if is_ready is None:
                is_ready = await setup_service.is_ready(config.guild_id)
                readiness_by_guild[config.guild_id] = is_ready

            if not is_ready:
                continue

            if not await self.repository.channels.list_rule_ids_for_channel(
                config.guild_id,
                config.channel_id,
            ):
                await _disable_channel_config(
                    self.repository,
                    self.log_service,
                    config,
                    reason="channel has no active AI analysis rules",
                )
                continue

            if await self.repository.batches.has_inflight_batch_for_channel(
                config.guild_id,
                config.channel_id,
            ):
                logging.info(
                    "[ai_analysis] coleta ignorada: batch em andamento guild=%s channel=%s",
                    config.guild_id,
                    config.channel_id,
                )
                continue

            if config.last_message_at is not None:
                elapsed_seconds = (
                    now - config.last_message_at.astimezone(UTC)
                ).total_seconds()
                if elapsed_seconds < config.collection_minutes * 60:
                    logging.info(
                        "[ai_analysis] coleta aguardando intervalo guild=%s channel=%s "
                        "elapsed=%.0fs required=%ss last_message_at=%s",
                        config.guild_id,
                        config.channel_id,
                        elapsed_seconds,
                        config.collection_minutes * 60,
                        config.last_message_at,
                    )
                    continue

            channel = await _resolve_channel(bot, config)
            if channel is None:
                await _disable_channel_config(
                    self.repository,
                    self.log_service,
                    config,
                    reason="channel not found or no longer visible to the bot",
                )
                continue

            missing_permissions = missing_watched_channel_permissions(channel)
            if missing_permissions:
                await _disable_channel_config(
                    self.repository,
                    self.log_service,
                    config,
                    reason=(
                        "missing bot permissions: "
                        f"{format_permission_list(missing_permissions)}"
                    ),
                )
                continue

            try:
                messages, newest_message_at = await _collect_messages(
                    channel,
                    config.last_message_at,
                )
            except discord.Forbidden:
                await _disable_channel_config(
                    self.repository,
                    self.log_service,
                    config,
                    reason="missing access when reading channel history",
                )
                continue
            except discord.NotFound:
                await _disable_channel_config(
                    self.repository,
                    self.log_service,
                    config,
                    reason="channel no longer exists",
                )
                continue
            except discord.HTTPException as exc:
                if _is_transient_discord_http_error(exc):
                    logging.warning(
                        "[ai_analysis] coleta ignorada por erro transitorio do Discord "
                        "guild=%s channel=%s status=%s error=%s",
                        config.guild_id,
                        config.channel_id,
                        getattr(exc, "status", None),
                        exc,
                    )
                    continue

                await self.log_service.failure(
                    guild_id=config.guild_id,
                    title="Falha ao coletar mensagens",
                    description="O bot nao conseguiu ler o historico do canal monitorado.",
                    fields=[
                        LogEmbedField("Canal", f"<#{config.channel_id}>"),
                        LogEmbedField("Erro", type(exc).__name__),
                        LogEmbedField("Mensagem", str(exc), inline=False),
                    ],
                )
                logging.exception(
                    "Failed to collect messages for guild %s channel %s: %s.",
                    config.guild_id,
                    config.channel_id,
                    exc,
                )
                continue

            if not messages:
                logging.info(
                    "[ai_analysis] coleta sem mensagens novas guild=%s channel=%s",
                    config.guild_id,
                    config.channel_id,
                )
                continue

            payload = _build_batch_payload(config, messages)
            queue_definition = get_queue_definition_by_handler(WORKER_HANDLER)
            batch = await self.repository.batches.create_batch(
                AIAnalysisBatch(
                    guild_id=config.guild_id,
                    channel_id=config.channel_id,
                    queue_name=queue_definition.queue_name,
                    start_message_at=config.last_message_at,
                    end_message_at=newest_message_at or now,
                    message_count=len(messages),
                    status="pending",
                    trigger_type="scheduled",
                )
            )
            await self.log_service.batch_created(batch)

            try:
                job = await self.queue_service.enqueue(
                    queue_definition.queue_name,
                    queue_definition.handler,
                    batch.id,
                    payload,
                )
            except Exception as exc:
                await self.repository.batches.mark_batch_failed(
                    batch.id,
                    str(exc),
                    error_type=type(exc).__name__,
                )
                failed_batch = await self.repository.batches.get_batch(batch.id or 0)
                await self.log_service.batch_failed(
                    failed_batch,
                    batch_id=batch.id or 0,
                    guild_id=config.guild_id,
                    channel_id=config.channel_id,
                    error=exc,
                )
                await self.log_service.failure(
                    guild_id=config.guild_id,
                    title="Falha ao enfileirar batch",
                    description="O bot coletou mensagens, mas nao conseguiu criar o job na fila.",
                    fields=[
                        LogEmbedField("Batch", str(batch.id or "-")),
                        LogEmbedField("Canal", f"<#{config.channel_id}>"),
                        LogEmbedField("Erro", type(exc).__name__),
                        LogEmbedField("Mensagem", str(exc), inline=False),
                    ],
                )
                logging.exception(
                    "[ai_analysis] falha ao enfileirar batch=%s guild=%s channel=%s: %s",
                    batch.id,
                    config.guild_id,
                    config.channel_id,
                    exc,
                )
                continue

            await self.repository.batches.set_batch_job_id(batch.id, job.id)
            batch.rq_job_id = job.id
            await self.log_service.batch_queued(
                batch,
                job_id=job.id,
            )

    @ai_analysis_collection_loop.before_loop
    async def before_ai_analysis_collection_loop(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(
        AIAnalysisCollectionTask(
            bot,
            bot.dependencies.repository,
            bot.dependencies.queue_service,
        )
    )
