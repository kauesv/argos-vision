from pathlib import Path                                                                                                                                                                                              
import sys                                                                                                                                                                     
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discord
from discord.ext import commands, tasks
from config import get_settings

# ==============================
# CONFIGURAÇÕES
# ==============================
config = get_settings()
TOKEN = config.discord_token

intents = discord.Intents.default()
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)


async def sync_guild(guild: discord.Guild) -> None:
    """Coleta apenas informações importantes da guild."""

    data = {
        "guild_id": guild.id,
        "name": guild.name,
        "owner_id": guild.owner_id,
        "member_count": guild.member_count,
        "created_at": guild.created_at.isoformat(),
        "preferred_locale": str(guild.preferred_locale),
        "verification_level": str(guild.verification_level),
        "features": guild.features,
        "icon": guild.icon.url if guild.icon else None,
        "invites": [
            {
                "code": invite.code,
                "url": invite.url,
                "channel": invite.channel.name,
                "inviter": invite.inviter,
                "uses": invite.uses,
                "max_uses": invite.max_uses,
                "max_age": invite.max_age,
                "temporary": invite.temporary,
                "created_at": invite.created_at,
                "expires_at": invite.expires_at,
            }
            for invite in await guild.invites()
        ],

        "channels": [
            {
                "id": channel.id,
                "name": channel.name,
                "type": channel.type.name,
                "position": channel.position,
                "category_id": channel.category_id,
            }
            for channel in guild.channels
        ],

        "roles": [
            {
                "id": role.id,
                "name": role.name,
                "position": role.position,
                "permissions": role.permissions.value,
            }
            for role in guild.roles
            if not role.is_default()  # ignora @everyone
        ],
    }

    print(f"\n{'=' * 60}")
    print(f"Sincronizando: {guild.name}")
    print(f"{'=' * 60}")

    for key, value in data.items():
        print(f"{key}: {value}")

    print()


@bot.event
async def on_ready():
    print(f"Logado como {bot.user}")

    # Sincroniza todas as guilds ao iniciar
    for guild in bot.guilds:
        await sync_guild(guild)

    if not daily_sync.is_running():
        daily_sync.start()


@bot.event
async def on_guild_join(guild: discord.Guild):
    print(f"Novo servidor: {guild.name}")
    await sync_guild(guild)


@tasks.loop(hours=24)
async def daily_sync():
    print("\nIniciando sincronização diária...\n")

    for guild in bot.guilds:
        await sync_guild(guild)


@daily_sync.before_loop
async def before_daily_sync():
    await bot.wait_until_ready()


bot.run(TOKEN)