from __future__ import annotations

from datetime import UTC, datetime

import discord
from discord.ext import commands, tasks

from domain.models import AIAnalysisChannelConfig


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
    configs = await bot.ai_analysis_repository.list_channel_configs()

    for config in configs:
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
            print(
                f"[ai_analysis] canal nao encontrado para guild={config.guild_id} channel={config.channel_id}"
            )
            continue

        messages, newest_message_at = await _collect_messages(channel, config.last_message_at)

        print(
            {
                "guild_id": config.guild_id,
                "channel_id": config.channel_id,
                "collection_minutes": config.collection_minutes,
                "last_message_at": (
                    config.last_message_at.isoformat() if config.last_message_at else None
                ),
                "collected_count": len(messages),
                "messages": [_serialize_message(message) for message in messages]
            }
        )

        await bot.ai_analysis_repository.touch_last_message_at(
            config.guild_id,
            config.channel_id,
            newest_message_at or now,
        )


@ai_analysis_collection_loop.before_loop
async def before_ai_analysis_collection_loop() -> None:
    await ai_analysis_collection_loop.__bot.wait_until_ready()  # type: ignore[attr-defined]


def register(bot: commands.Bot) -> None:
    ai_analysis_collection_loop.__bot = bot  # type: ignore[attr-defined]

    if not ai_analysis_collection_loop.is_running():
        ai_analysis_collection_loop.start()
