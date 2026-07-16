COMMAND_EXTENSIONS: tuple[str, ...] = (
    "bot_discord.commands.prefix.ping",
    "bot_discord.commands.slash.ping",
    "bot_discord.features.ai_analysis.presentation.discord.group",
    "bot_discord.features.ai_usage.presentation.discord.group",
    "bot_discord.features.guild_settings.presentation.discord.command",
    "bot_discord.features.queue_admin.presentation.discord.group",
)

RUNTIME_EXTENSIONS: tuple[str, ...] = (
    "bot_discord.integrations.discord.events.client",
    "bot_discord.integrations.discord.events.guild",
    "bot_discord.integrations.discord.events.member",
    "bot_discord.integrations.discord.events.message",
    "bot_discord.integrations.discord.events.reaction",
    "bot_discord.features.ai_analysis.presentation.discord.tasks.ai_analysis_collection",
)

EXTENSIONS: tuple[str, ...] = COMMAND_EXTENSIONS + RUNTIME_EXTENSIONS
