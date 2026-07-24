from config import get_settings
from infrastructure.queue.rq import build_queues, build_redis_connection
from infrastructure.queue.service import QueuePolicy, QueueService
from rq import Worker
from rq.serializers import JSONSerializer
from workers.ai_analysis_recovery import recover_interrupted_ai_analysis_batches_sync


def main() -> None:
    settings = get_settings()
    queues = build_queues(settings)
    if not queues:
        raise ValueError("Nenhuma fila registrada para subir no worker.")

    queue_service = QueueService(
        queues,
        QueuePolicy(
            result_ttl=settings.rq_result_ttl,
            failure_ttl=settings.rq_failure_ttl,
            retry_max=settings.rq_retry_max,
            retry_interval_seconds=settings.rq_retry_interval_seconds,
            job_timeout=settings.rq_job_timeout,
            job_ttl=settings.rq_job_ttl,
        ),
    )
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
