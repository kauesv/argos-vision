from __future__ import annotations

from dataclasses import dataclass

from discord import app_commands


@dataclass(frozen=True)
class QueueDefinition:
    display_name: str
    queue_name: str
    handler: str


QUEUE_DEFINITIONS: tuple[QueueDefinition, ...] = (
    QueueDefinition(
        display_name="AI Analysis Collection",
        queue_name="ai-analysis-collection",
        handler="workers.ai_analysis_jobs.process_ai_analysis_batch",
    ),
)

QUEUE_DEFINITIONS_BY_NAME = {
    definition.queue_name: definition for definition in QUEUE_DEFINITIONS
}
QUEUE_DEFINITIONS_BY_HANDLER = {
    definition.handler: definition for definition in QUEUE_DEFINITIONS
}


def list_queue_definitions() -> tuple[QueueDefinition, ...]:
    return QUEUE_DEFINITIONS


def build_queue_choices() -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=definition.display_name, value=definition.queue_name)
        for definition in QUEUE_DEFINITIONS
    ]


def get_queue_definition(queue_name: str) -> QueueDefinition:
    try:
        return QUEUE_DEFINITIONS_BY_NAME[queue_name]
    except KeyError as exc:
        available_names = ", ".join(
            f"`{definition.queue_name}`" for definition in QUEUE_DEFINITIONS
        )
        raise ValueError(
            f"Fila `{queue_name}` nao suportada. Filas disponiveis hoje: {available_names}."
        ) from exc


def get_queue_definition_by_handler(handler: str) -> QueueDefinition:
    try:
        return QUEUE_DEFINITIONS_BY_HANDLER[handler]
    except KeyError as exc:
        available_handlers = ", ".join(
            f"`{definition.handler}`" for definition in QUEUE_DEFINITIONS
        )
        raise ValueError(
            f"Handler `{handler}` nao suportado. Handlers disponiveis hoje: {available_handlers}."
        ) from exc
