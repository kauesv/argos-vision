import logging

from discord.ext import commands


async def on_ready() -> None:
    logging.info("Logado como %s | ID: %s", on_ready.__bot.user, on_ready.__bot.user.id)


async def on_connect() -> None:
    logging.info("Gateway conectado ao Discord.")


async def on_disconnect() -> None:
    logging.warning("Gateway desconectado do Discord.")


async def on_resumed() -> None:
    logging.info("Sessao do gateway retomada.")


async def on_error(event: str, *args, **kwargs) -> None:
    logging.exception("Erro no evento %s", event)


async def on_socket_raw_receive(msg: str) -> None:
    logging.debug("Payload recebido do gateway: %s", msg)


async def on_socket_raw_send(payload: str) -> None:
    logging.debug("Payload enviado ao gateway: %s", payload)


def register(bot: commands.Bot) -> None:
    on_ready.__bot = bot  # type: ignore[attr-defined]
    bot.add_listener(on_ready)
    bot.add_listener(on_connect)
    bot.add_listener(on_disconnect)
    bot.add_listener(on_resumed)
    bot.add_listener(on_error)
    bot.add_listener(on_socket_raw_receive)
    bot.add_listener(on_socket_raw_send)
