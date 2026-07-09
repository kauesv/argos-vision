from __future__ import annotations

import asyncio
from pathlib import Path

from config import get_settings
from database.connection import Database
from infrastructure.queue.rq import build_queues, build_redis_connection
from rq import Worker
from rq.serializers import JSONSerializer


async def initialize_database() -> None:
    settings = get_settings()
    database = Database(settings.sqlite_path)
    schema_sql = Path("database/schemas/tables.sql").read_text(encoding="utf-8")
    await database.initialize(schema_sql)


def main() -> None:
    asyncio.run(initialize_database())
    settings = get_settings()
    queues = build_queues(settings)
    if not queues:
        raise ValueError("Nenhuma fila registrada para subir no worker.")

    connection = build_redis_connection(settings)
    worker = Worker(
        list(queues.values()),
        connection=connection,
        serializer=JSONSerializer,
    )
    worker.work()


if __name__ == "__main__":
    main()
