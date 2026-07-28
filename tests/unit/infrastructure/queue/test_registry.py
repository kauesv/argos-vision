import pytest

from infrastructure.queue.registry import (
    AI_ANALYSIS_BATCH_HANDLER,
    get_queue_definition,
    get_queue_definition_by_handler,
    list_queue_definitions,
)


def test_list_queue_definitions_exposes_ai_analysis_collection_queue() -> None:
    definitions = list_queue_definitions()

    assert len(definitions) == 1
    assert definitions[0].queue_name == "ai-analysis-collection"
    assert definitions[0].handler == AI_ANALYSIS_BATCH_HANDLER


def test_get_queue_definition_by_name_and_handler_return_same_definition() -> None:
    by_name = get_queue_definition("ai-analysis-collection")
    by_handler = get_queue_definition_by_handler(AI_ANALYSIS_BATCH_HANDLER)

    assert by_name == by_handler


def test_unknown_queue_name_raises_with_available_queues() -> None:
    with pytest.raises(ValueError, match="Filas disponiveis"):
        get_queue_definition("missing")
