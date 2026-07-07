from discord.ext import commands
from actions import timeout_user, ban_user, kick_user


async def punish_spam(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
) -> None:
    await timeout_user(
        bot=bot,
        guild_id=guild_id,
        user_id=user_id,
        seconds=3600,
        reason="Spam detectado pelo Argos Vision",
    )


async def punish_raid(
    bot: commands.Bot,
    guild_id: int,
    user_id: int,
) -> None:
    await ban_user(
        bot=bot,
        guild_id=guild_id,
        user_id=user_id,
        reason="Raid detectada pelo Argos Vision",
        delete_message_seconds=86400,
    )

await punish_spam(
    bot=bot,
    guild_id=123456789012345678,
    user_id=111111111111111111,
)