import sys                                                                                                                                                                                                            
from pathlib import Path                                                                                                                                                                                              
                                                                                                                                                                                                                    
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discord
from discord.ext import commands, tasks
from config import get_settings

# ==============================
# CONFIGURAÇÕES
# ==============================
config = get_settings()
TOKEN = config.discord_token

CHANNEL_ID = 714153865703981130

# Coloque 0 caso queira ler todas as mensagens existentes
ultimo_id = 1516987554912534641

# =====================================
# BOT
# =====================================
class MeuBot(commands.Bot):

    async def setup_hook(self):
        print("Bot iniciando...")
        sincronizar.start()


intents = discord.Intents.default()
intents.message_content = True

bot = MeuBot(
    command_prefix="!",
    intents=intents
)

# =====================================
# COLETA
# =====================================
async def coletar_mensagens(
    channel: discord.TextChannel,
    ultimo_id: int
) -> int:

    if ultimo_id == 0:
        history = channel.history(
            oldest_first=True,
            limit=None
        )
    else:
        history = channel.history(
            after=discord.Object(id=ultimo_id),
            oldest_first=True,
            limit=None
        )

    encontrou = False

    async for message in history:

        encontrou = True

        print("=" * 50)
        print(f"Guild: {message.guild}")
        print(f"ID: {message.id}")
        print(f"Autor: {message.author}")
        print(f"Autor ID: {message.author.id}")
        print(f"Conteúdo: {message.content}")
        print(f"Canal: {message.channel}")
        print(f"Criada em: {message.created_at}")
        print(f"Editada em: {message.edited_at}")
        print(f"Fixada: {message.pinned}")
        print(f"TTS: {message.tts}")
        print(f"Tipo: {message.type}")
        print(f"URL da Mensagem: {message.jump_url}")

        print(f"Anexos: {len(message.attachments)}")
        for attachment in message.attachments:
            print(f"  Nome: {attachment.filename}")
            print(f"  URL: {attachment.url}")
            print(f"  Tamanho: {attachment.size}")

        print(f"Embeds: {len(message.embeds)}")

        print(f"Reações: {len(message.reactions)}")
        for reaction in message.reactions:
            print(f"  {reaction.emoji} ({reaction.count})")

        print(f"Mentions: {[user.name for user in message.mentions]}")
        print(f"Role Mentions: {[role.name for role in message.role_mentions]}")
        print(f"Channel Mentions: {[c.name for c in message.channel_mentions]}")

        ultimo_id = message.id

    if not encontrou:
        print("Nenhuma mensagem nova.")

    return ultimo_id

# =====================================
# TASK
# =====================================
@tasks.loop(seconds=30)
async def sincronizar():

    global ultimo_id

    channel = bot.get_channel(CHANNEL_ID)

    if channel is None:
        print("Canal não encontrado.")
        return

    ultimo_id = await coletar_mensagens(
        channel,
        ultimo_id
    )

    print(f"Último ID atualizado: {ultimo_id}")

# =====================================
# BEFORE LOOP
# =====================================
@sincronizar.before_loop
async def before():

    await bot.wait_until_ready()

# =====================================
# START
# =====================================
bot.run(TOKEN)