from config import get_settings
from infrastructure.queue.rq import build_queues, build_redis_connection
from rq import Worker
from rq.serializers import JSONSerializer


def main() -> None:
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
