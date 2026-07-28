import pytest

from infrastructure.queue.registry import AI_ANALYSIS_BATCH_HANDLER


pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_queue_service_enqueue_fetch_snapshot_and_delete(integration_queue_service) -> None:
    service, queue = integration_queue_service
    payload = {
        "guild_id": 123,
        "channel_id": 456,
        "messages": [{"id": 1, "content": "hello"}],
    }

    job = await service.enqueue(
        queue.name,
        AI_ANALYSIS_BATCH_HANDLER,
        99,
        payload,
    )
    snapshot = await service.fetch_job_snapshot(queue.name, job.id)

    assert snapshot.id == job.id
    assert snapshot.origin == queue.name
    assert snapshot.payload == payload

    deletion = await service.delete_job(queue.name, job.id)

    assert deletion.job_found is True
    assert deletion.job_deleted is True
    assert await service.fetch_job_snapshot(queue.name, job.id) is None


@pytest.mark.asyncio
async def test_queue_service_reports_missing_job(integration_queue_service) -> None:
    service, queue = integration_queue_service

    assert await service.fetch_job_snapshot(queue.name, "missing-job") is None

    deletion = await service.delete_job(queue.name, "missing-job")

    assert deletion.job_found is False
    assert deletion.job_deleted is False


@pytest.mark.asyncio
async def test_queue_service_rejects_unknown_queue(integration_queue_service) -> None:
    service, _ = integration_queue_service

    assert service.has_queue("missing") is False
    with pytest.raises(ValueError, match="nao foi inicializada"):
        await service.fetch_job_snapshot("missing", "job-id")
