from __future__ import annotations

from typing import Any

import discord
from discord.ext import commands

from bot_discord.integrations.discord.rest.action_executor import DiscordActionExecutor
from services.ai_analysis_logging import DiscordLogClient, LogEmbed


def _to_discord_embed(embed: LogEmbed) -> discord.Embed:
    discord_embed = discord.Embed(
        title=embed.title,
        description=embed.description,
        color=discord.Color(embed.color),
    )
    for field in embed.fields:
        discord_embed.add_field(
            name=field.name,
            value=field.value,
            inline=field.inline,
        )
    if embed.footer:
        discord_embed.set_footer(text=embed.footer)
    if embed.timestamp:
        discord_embed.timestamp = embed.timestamp
    return discord_embed


def _to_rest_embed(embed: LogEmbed) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": embed.title,
        "description": embed.description,
        "color": embed.color,
        "fields": [
            {
                "name": field.name,
                "value": field.value,
                "inline": field.inline,
            }
            for field in embed.fields
        ],
    }
    if embed.footer:
        payload["footer"] = {"text": embed.footer}
    if embed.timestamp:
        payload["timestamp"] = embed.timestamp.isoformat()
    return payload


class BotDiscordLogClient(DiscordLogClient):
    def __init__(self, bot: commands.Bot) -> None:
        self._bot = bot

    async def send_embed(
        self,
        *,
        channel_id: int,
        embed: LogEmbed,
        content: str | None = None,
    ) -> str:
        channel = self._bot.get_channel(channel_id)
        if channel is None:
            channel = await self._bot.fetch_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise TypeError(f"Canal {channel_id} nao aceita mensagens.")

        message = await channel.send(
            content=content,
            embed=_to_discord_embed(embed),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return str(message.id)

    async def edit_embed(
        self,
        *,
        channel_id: int,
        message_id: str,
        embed: LogEmbed,
        content: str | None = None,
    ) -> None:
        channel = self._bot.get_channel(channel_id)
        if channel is None:
            channel = await self._bot.fetch_channel(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise TypeError(f"Canal {channel_id} nao aceita mensagens.")

        message = await channel.fetch_message(int(message_id))
        await message.edit(
            content=content,
            embed=_to_discord_embed(embed),
            allowed_mentions=discord.AllowedMentions.none(),
        )


class RestDiscordLogClient(DiscordLogClient):
    def __init__(self, executor: DiscordActionExecutor) -> None:
        self._executor = executor

    async def send_embed(
        self,
        *,
        channel_id: int,
        embed: LogEmbed,
        content: str | None = None,
    ) -> str:
        message = await self._executor.send_channel_embed(
            channel_id,
            _to_rest_embed(embed),
            content=content,
        )
        message_id = message.get("id")
        if message_id is None:
            raise RuntimeError("Discord API nao retornou id da mensagem de log.")
        return str(message_id)

    async def edit_embed(
        self,
        *,
        channel_id: int,
        message_id: str,
        embed: LogEmbed,
        content: str | None = None,
    ) -> None:
        await self._executor.edit_channel_embed(
            channel_id,
            message_id,
            _to_rest_embed(embed),
            content=content,
        )
