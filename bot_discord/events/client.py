import logging

from discord.ext import commands

_gateway_state = {
    "disconnect_count": 0,
    "saw_disconnect": False,
}


async def on_ready() -> None:
    if _gateway_state["saw_disconnect"]:
        logging.info(
            "Bot pronto novamente apos desconexao do gateway. user=%s user_id=%s disconnects=%s",
            on_ready.__bot.user,
            on_ready.__bot.user.id,
            _gateway_state["disconnect_count"],
        )
        _gateway_state["saw_disconnect"] = False
        return

    logging.info("Logado como %s | ID: %s", on_ready.__bot.user, on_ready.__bot.user.id)


async def on_connect() -> None:
    if _gateway_state["saw_disconnect"]:
        logging.info(
            "Gateway reconectado ao Discord apos desconexao. total_disconnects=%s",
            _gateway_state["disconnect_count"],
        )
        return

    logging.info("Gateway conectado ao Discord.")


async def on_disconnect() -> None:
    _gateway_state["disconnect_count"] += 1
    _gateway_state["saw_disconnect"] = True
    logging.warning(
        "Gateway desconectado do Discord. total_disconnects=%s",
        _gateway_state["disconnect_count"],
    )


async def on_resumed() -> None:
    logging.info(
        "Sessao do gateway retomada. total_disconnects=%s",
        _gateway_state["disconnect_count"],
    )
    _gateway_state["saw_disconnect"] = False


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
