import logging
from datetime import UTC, datetime

import discord
from discord.ext import commands, tasks

from bot_discord.services.ai_analysis_setup import AIAnalysisSetupService
from domain.models import AIAnalysisBatch, AIAnalysisChannelConfig
from infrastructure.queue.registry import get_queue_definition_by_handler

WORKER_HANDLER = "workers.ai_analysis_jobs.process_ai_analysis_batch"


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
    async for message in channel.history(**history_kwargs):
        messages.append(message)

    if messages:
        return messages, messages[-1].created_at

    return messages, None


async def _disable_channel_config(
    bot: commands.Bot,
    config: AIAnalysisChannelConfig,
    *,
    reason: str,
) -> None:
    await bot.ai_analysis_repositories.channels.soft_delete_channel_config(
        config.guild_id,
        config.channel_id,
    )
    logging.warning(
        "AI analysis disabled for guild %s channel %s: %s.",
        config.guild_id,
        config.channel_id,
        reason,
    )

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
        "reactions": [
            _serialize_reaction(reaction) for reaction in message.reactions
        ],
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




@tasks.loop(minutes=1)
async def ai_analysis_collection_loop() -> None:
    """
    Loop task responsável por coletar mensagens de canais configurados para análise de IA em intervalos definidos.
    Para cada configuração de canal, verifica se já passou o tempo suficiente desde a última mensagem analisada.
    Caso não tenha passado o período, sinaliza no log e pula para a próxima configuração(Canal).
    """
    # print(f"Task: ai_analysis_collection_loop")
    bot = ai_analysis_collection_loop.__bot  # type: ignore[attr-defined]
    now = datetime.now(UTC)
    configs = await bot.ai_analysis_repositories.channels.list_channel_configs()
    setup_service = AIAnalysisSetupService(bot.ai_analysis_repositories)
    readiness_by_guild: dict[int, bool] = {}

    for config in configs:
        is_ready = readiness_by_guild.get(config.guild_id)
        if is_ready is None:
            is_ready = await setup_service.is_ready(config.guild_id)
            readiness_by_guild[config.guild_id] = is_ready

        if not is_ready:
            continue

        if await bot.ai_analysis_repositories.batches.has_inflight_batch_for_channel(
            config.guild_id,
            config.channel_id,
        ):
            continue

        if config.last_message_at is not None:
            elapsed_seconds = (now - config.last_message_at.astimezone(UTC)).total_seconds()
            if elapsed_seconds < config.collection_minutes * 60:
                # print(f"[ai_analysis] Fora do horário de coleta para guild={config.guild_id} channel={config.channel_id}. "
                #       f"Passaram-se apenas {elapsed_seconds/60:.1f} minutos, mínimo requerido: {config.collection_minutes} minutos.")
                continue
            # else:
            #     print(f"[ai_analysis] Dentro do horário de coleta para guild={config.guild_id} channel={config.channel_id}.")

        channel = await _resolve_channel(bot, config)
        if channel is None:
            await _disable_channel_config(
                bot,
                config,
                reason="channel not found or no longer visible to the bot",
            )
            continue

        try:
            messages, newest_message_at = await _collect_messages(
                channel,
                config.last_message_at,
            )
        except discord.Forbidden:
            await _disable_channel_config(
                bot,
                config,
                reason="missing access when reading channel history",
            )
            continue
        except discord.NotFound:
            await _disable_channel_config(
                bot,
                config,
                reason="channel no longer exists",
            )
            continue
        except discord.HTTPException as exc:
            logging.exception(
                "Failed to collect messages for guild %s channel %s: %s.",
                config.guild_id,
                config.channel_id,
                exc,
            )
            continue

        if not messages:
            continue

        payload = _build_batch_payload(config, messages)
        queue_definition = get_queue_definition_by_handler(WORKER_HANDLER)
        batch = await bot.ai_analysis_repositories.batches.create_batch(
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

        try:
            job = await bot.queue_service.enqueue(
                queue_definition.queue_name,
                queue_definition.handler,
                batch.id,
                payload,
            )
        except Exception as exc:
            await bot.ai_analysis_repositories.batches.mark_batch_failed(batch.id, str(exc))
            logging.exception(
                "[ai_analysis] falha ao enfileirar batch=%s guild=%s channel=%s: %s",
                batch.id,
                config.guild_id,
                config.channel_id,
                exc,
            )
            continue

        await bot.ai_analysis_repositories.batches.set_batch_job_id(batch.id, job.id)


@ai_analysis_collection_loop.before_loop
async def before_ai_analysis_collection_loop() -> None:
    await ai_analysis_collection_loop.__bot.wait_until_ready()  # type: ignore[attr-defined]


def register(bot: commands.Bot) -> None:
    ai_analysis_collection_loop.__bot = bot  # type: ignore[attr-defined]

    if not ai_analysis_collection_loop.is_running():
        ai_analysis_collection_loop.start()
