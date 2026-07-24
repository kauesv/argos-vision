from config import Settings
from infrastructure.queue.rq import build_queues
from infrastructure.queue.service import QueuePolicy, QueueService
from rq import Queue


def build_queue_service(
    settings: Settings,
    queues: dict[str, Queue] | None = None,
) -> QueueService:
    return QueueService(
        queues or build_queues(settings),
        QueuePolicy(
            result_ttl=settings.rq_result_ttl,
            failure_ttl=settings.rq_failure_ttl,
            retry_max=settings.rq_retry_max,
            retry_interval_seconds=settings.rq_retry_interval_seconds,
            job_timeout=settings.rq_job_timeout,
            job_ttl=settings.rq_job_ttl,
        ),
    )
