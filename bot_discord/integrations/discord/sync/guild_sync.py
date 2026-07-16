import json
import logging

import discord

from domain.models import Guild
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


async def _fetch_guild_invites(guild: discord.Guild) -> list[dict[str, object | None]]:
    try:
        invites = await guild.invites()
    except discord.Forbidden:
        logging.warning(
            "Missing permission to fetch invites for guild %s (%s); continuing without invites.",
            guild.name,
            guild.id,
        )
        return []
    except discord.HTTPException as exc:
        logging.warning(
            "Failed to fetch invites for guild %s (%s): %s; continuing without invites.",
            guild.name,
            guild.id,
            exc,
        )
        return []

    return [
        {
            "code": invite.code,
            "url": invite.url,
            "channel": invite.channel.name if invite.channel else None,
            "inviter": invite.inviter.id if invite.inviter else None,
            "uses": invite.uses,
            "max_uses": invite.max_uses,
            "max_age": invite.max_age,
            "temporary": invite.temporary,
            "created_at": invite.created_at.isoformat() if invite.created_at else None,
            "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
        }
        for invite in invites
    ]


async def build_guild_model(
    guild: discord.Guild,
    *,
    is_enabled: bool = True,
    ai_analysis_enabled: bool = False,
) -> Guild:
    invites = await _fetch_guild_invites(guild)

    return Guild(
        id=guild.id,
        name=guild.name,
        owner_id=guild.owner_id,
        url_invite=json.dumps(invites, ensure_ascii=True),
        url_logo=str(guild.icon.url) if guild.icon else None,
        count_member=guild.member_count,
        preferred_locale=str(guild.preferred_locale),
        date_time_created=guild.created_at,
        is_enabled=is_enabled,
        ai_analysis_enabled=ai_analysis_enabled,
    )


async def sync_guild(
    repository: AiAnalysisRepository,
    guild: discord.Guild,
    *,
    reason: str,
) -> Guild:
    existing = await repository.guilds.get_guild(guild.id, include_deleted=True)
    ai_analysis_enabled = existing.ai_analysis_enabled if existing is not None else False
    persisted = await repository.guilds.upsert_guild(
        await build_guild_model(
            guild,
            is_enabled=True,
            ai_analysis_enabled=ai_analysis_enabled,
        )
    )
    logging.info("Guild synchronized: %s (%s) [%s]", guild.name, guild.id, reason)
    return persisted


async def ensure_guild_exists(
    repository: AiAnalysisRepository,
    guild: discord.Guild,
) -> Guild:
    existing = await repository.guilds.get_guild(guild.id)
    if existing is not None:
        return existing

    return await sync_guild(repository, guild, reason="command_fallback")


async def sync_all_guilds(
    repository: AiAnalysisRepository,
    guilds: list[discord.Guild],
    *,
    reason: str,
) -> None:
    visible_guild_ids = {guild.id for guild in guilds}

    for guild in guilds:
        await sync_guild(repository, guild, reason=reason)

    persisted_guilds = await repository.guilds.list_guilds()
    for persisted_guild in persisted_guilds:
        if persisted_guild.id in visible_guild_ids:
            continue

        await repository.guilds.soft_delete_guild(persisted_guild.id)
        logging.info(
            "Guild marked as removed after sync: %s (%s) [%s]",
            persisted_guild.name,
            persisted_guild.id,
            reason,
        )
