import logging

from discord.ext import commands


class ClientEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.disconnect_count = 0
        self.saw_disconnect = False

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self.saw_disconnect:
            logging.info(
                "Bot pronto novamente apos desconexao do gateway. user=%s user_id=%s disconnects=%s",
                self.bot.user,
                self.bot.user.id if self.bot.user else None,
                self.disconnect_count,
            )
            self.saw_disconnect = False
            return

        logging.info(
            "Logado como %s | ID: %s",
            self.bot.user,
            self.bot.user.id if self.bot.user else None,
        )

    @commands.Cog.listener()
    async def on_connect(self) -> None:
        if self.saw_disconnect:
            logging.info(
                "Gateway reconectado ao Discord apos desconexao. total_disconnects=%s",
                self.disconnect_count,
            )
            return

        logging.info("Gateway conectado ao Discord.")

    @commands.Cog.listener()
    async def on_disconnect(self) -> None:
        self.disconnect_count += 1
        self.saw_disconnect = True
        logging.warning(
            "Gateway desconectado do Discord. total_disconnects=%s",
            self.disconnect_count,
        )

    @commands.Cog.listener()
    async def on_resumed(self) -> None:
        logging.info(
            "Sessao do gateway retomada. total_disconnects=%s",
            self.disconnect_count,
        )
        self.saw_disconnect = False

    @commands.Cog.listener()
    async def on_error(self, event: str, *args, **kwargs) -> None:
        logging.exception("Erro no evento %s", event)

    @commands.Cog.listener()
    async def on_socket_raw_receive(self, msg: str) -> None:
        logging.debug("Payload recebido do gateway: %s", msg)

    @commands.Cog.listener()
    async def on_socket_raw_send(self, payload: str) -> None:
        logging.debug("Payload enviado ao gateway: %s", payload)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ClientEvents(bot))
