import asyncio
from dataclasses import dataclass
from typing import Any

from rq import Queue, Retry
from rq.job import Job


@dataclass(frozen=True, slots=True)
class EnqueuedJob:
    id: str


@dataclass(frozen=True, slots=True)
class JobSnapshot:
    id: str
    origin: str
    status: str
    payload: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class JobDeletionResult:
    job_found: bool
    job_deleted: bool


@dataclass(frozen=True, slots=True)
class QueuePolicy:
    result_ttl: int
    failure_ttl: int
    retry_max: int
    retry_interval_seconds: int
    job_timeout: int
    job_ttl: int | None = None


class QueueService:
    """Async-safe wrapper for RQ operations used by the Discord bot runtime."""

    def __init__(self, queues: dict[str, Queue], policy: QueuePolicy) -> None:
        self._queues = queues
        self._policy = policy

    @property
    def job_timeout_seconds(self) -> int:
        return self._policy.job_timeout

    def has_queue(self, queue_name: str) -> bool:
        return queue_name in self._queues

    def list_queue_names(self) -> tuple[str, ...]:
        return tuple(self._queues)

    async def enqueue(
        self,
        queue_name: str,
        handler: str,
        *args: Any,
    ) -> EnqueuedJob:
        enqueue_kwargs: dict[str, Any] = {
            "result_ttl": self._policy.result_ttl,
            "failure_ttl": self._policy.failure_ttl,
        }
        retry = self._build_retry()
        if retry is not None:
            enqueue_kwargs["retry"] = retry
        if self._policy.job_ttl is not None:
            enqueue_kwargs["ttl"] = self._policy.job_ttl

        job = await asyncio.to_thread(
            self._queue_for(queue_name).enqueue,
            handler,
            *args,
            **enqueue_kwargs,
        )
        return EnqueuedJob(id=job.id)

    async def fetch_job_snapshot(
        self,
        queue_name: str,
        job_id: str,
    ) -> JobSnapshot | None:
        return await asyncio.to_thread(self._fetch_job_snapshot_sync, queue_name, job_id)

    async def delete_job(self, queue_name: str, job_id: str) -> JobDeletionResult:
        return await asyncio.to_thread(self._delete_job_sync, queue_name, job_id)

    def _queue_for(self, queue_name: str) -> Queue:
        try:
            return self._queues[queue_name]
        except KeyError as exc:
            raise ValueError(
                f"Fila `{queue_name}` nao foi inicializada no runtime atual."
            ) from exc

    def _build_retry(self) -> Retry | None:
        if self._policy.retry_max <= 0:
            return None
        return Retry(
            max=self._policy.retry_max,
            interval=max(0, self._policy.retry_interval_seconds),
        )

    @staticmethod
    def _payload_from_job(job: Job | None) -> dict[str, Any] | None:
        if job is None or len(job.args) < 2:
            return None

        payload = job.args[1]
        return payload if isinstance(payload, dict) else None

    def _fetch_job_snapshot_sync(
        self,
        queue_name: str,
        job_id: str,
    ) -> JobSnapshot | None:
        job = self._queue_for(queue_name).fetch_job(job_id)
        if job is None:
            return None

        return JobSnapshot(
            id=job.id,
            origin=job.origin,
            status=job.get_status(),
            payload=self._payload_from_job(job),
        )

    def _delete_job_sync(self, queue_name: str, job_id: str) -> JobDeletionResult:
        job = self._queue_for(queue_name).fetch_job(job_id)
        if job is None:
            return JobDeletionResult(job_found=False, job_deleted=False)

        try:
            job.cancel()
        except Exception:
            pass

        job.delete()
        return JobDeletionResult(job_found=True, job_deleted=True)
