from config import get_settings
from infrastructure.queue.factory import build_queue_service
from infrastructure.queue.rq import build_queues, build_redis_connection
from rq import Worker
from rq.serializers import JSONSerializer
from workers.ai_analysis_recovery import recover_interrupted_ai_analysis_batches_sync


def main() -> None:
    settings = get_settings()
    queues = build_queues(settings)
    if not queues:
        raise ValueError("Nenhuma fila registrada para subir no worker.")

    queue_service = build_queue_service(settings, queues)
    recover_interrupted_ai_analysis_batches_sync(
        settings=settings,
        queue_service=queue_service,
    )

    connection = build_redis_connection(settings)
    worker = Worker(
        list(queues.values()),
        connection=connection,
        serializer=JSONSerializer,
    )
    worker.work(with_scheduler=settings.rq_worker_with_scheduler)


if __name__ == "__main__":
    main()
