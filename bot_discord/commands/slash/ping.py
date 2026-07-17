import discord
from discord import app_commands
from discord.ext import commands


@app_commands.command(
    name="ping",
    description="Mostra a latência do bot.",
)
async def ping(interaction: discord.Interaction) -> None:
    latency = round(interaction.client.latency * 1000)

    await interaction.response.send_message(
        f"Pong!\nLatencia: **{latency}ms**"
    )


async def setup(bot: commands.Bot) -> None:
    bot.tree.add_command(ping)
