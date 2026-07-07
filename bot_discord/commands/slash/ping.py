import discord
from discord import app_commands


@app_commands.command(
    name="ping",
    description="Mostra a latência do bot"
)
async def ping(interaction: discord.Interaction):
    latency = round(interaction.client.latency * 1000)

    await interaction.response.send_message(
        f"🏓 Pong!\nLatência: **{latency}ms**"
    )