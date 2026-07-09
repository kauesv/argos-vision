from __future__ import annotations

from redis import Redis
from rq import Queue
from rq.serializers import JSONSerializer

from config import Settings
from infrastructure.queue.registry import get_queue_definition, list_queue_definitions


def build_redis_connection(settings: Settings) -> Redis:
    return Redis.from_url(settings.redis_url)


def build_queue(settings: Settings, queue_name: str) -> Queue:
    connection = build_redis_connection(settings)
    definition = get_queue_definition(queue_name)
    return Queue(
        name=definition.queue_name,
        connection=connection,
        default_timeout=settings.rq_job_timeout,
        serializer=JSONSerializer,
    )


def build_queues(settings: Settings) -> dict[str, Queue]:
    return {
        definition.queue_name: build_queue(settings, definition.queue_name)
        for definition in list_queue_definitions()
    }
