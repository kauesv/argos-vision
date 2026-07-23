from datetime import UTC, datetime

from domain.models import AIAnalysisBatch, BatchStatus
from repositories.base import BaseRepository


class BatchRepository(BaseRepository):
    @classmethod
    def _hydrate_batch(cls, row) -> AIAnalysisBatch:
        return AIAnalysisBatch(
            id=row["id"],
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            queue_name=row["queue_name"],
            source_batch_id=row["source_batch_id"],
            start_message_at=cls._parse_datetime(row["start_message_at"]),
            end_message_at=cls._parse_datetime(row["end_message_at"]),
            message_count=row["message_count"],
            status=row["status"],
            trigger_type=row["trigger_type"],
            attempt_count=row["attempt_count"],
            rq_job_id=row["rq_job_id"],
            log_message_id=row["log_message_id"],
            error_type=row["error_type"],
            error_message=row["error_message"],
            processing_started_at=cls._parse_datetime(row["processing_started_at"]),
            finished_at=cls._parse_datetime(row["finished_at"]),
            processed_at=cls._parse_datetime(row["processed_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def create_batch(self, batch: AIAnalysisBatch) -> AIAnalysisBatch:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                INSERT INTO ai_analysis_batch (
                    guild_id,
                    channel_id,
                    queue_name,
                    source_batch_id,
                    start_message_at,
                    end_message_at,
                    message_count,
                    status,
                    trigger_type,
                    attempt_count,
                    rq_job_id,
                    log_message_id,
                    error_type,
                    error_message,
                    processing_started_at,
                    finished_at,
                    processed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING id
                """,
                (
                    batch.guild_id,
                    batch.channel_id,
                    batch.queue_name,
                    batch.source_batch_id,
                    self._serialize_datetime(batch.start_message_at),
                    self._serialize_datetime(batch.end_message_at),
                    batch.message_count,
                    batch.status,
                    batch.trigger_type,
                    batch.attempt_count,
                    batch.rq_job_id,
                    batch.log_message_id,
                    batch.error_type,
                    batch.error_message,
                    self._serialize_datetime(batch.processing_started_at),
                    self._serialize_datetime(batch.finished_at),
                    self._serialize_datetime(batch.processed_at),
                ),
            )
            await connection.commit()
            batch_id = cursor.lastrowid

        persisted = await self.get_batch(batch_id)
        if persisted is None:
            raise LookupError(f"Batch {batch_id} was not persisted.")
        return persisted

    async def get_batch(self, batch_id: int) -> AIAnalysisBatch | None:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT id, guild_id, channel_id, queue_name, source_batch_id,
                       start_message_at, end_message_at, message_count, status,
                       trigger_type, attempt_count, rq_job_id, log_message_id, error_type,
                       error_message, processing_started_at, finished_at,
                       processed_at, updated_at, created_at
                FROM ai_analysis_batch
                WHERE id = ?
                """,
                (batch_id,),
            )
            row = await cursor.fetchone()

        return self._hydrate_batch(row) if row else None

    async def get_batch_by_rq_job_id(self, rq_job_id: str) -> AIAnalysisBatch | None:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT id, guild_id, channel_id, queue_name, source_batch_id,
                       start_message_at, end_message_at, message_count, status,
                       trigger_type, attempt_count, rq_job_id, log_message_id, error_type,
                       error_message, processing_started_at, finished_at,
                       processed_at, updated_at, created_at
                FROM ai_analysis_batch
                WHERE rq_job_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (rq_job_id,),
            )
            row = await cursor.fetchone()

        return self._hydrate_batch(row) if row else None

    async def list_batches(self, *, limit: int = 100) -> list[AIAnalysisBatch]:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT id, guild_id, channel_id, queue_name, source_batch_id,
                       start_message_at, end_message_at, message_count, status,
                       trigger_type, attempt_count, rq_job_id, log_message_id, error_type,
                       error_message, processing_started_at, finished_at,
                       processed_at, updated_at, created_at
                FROM ai_analysis_batch
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()

        return [self._hydrate_batch(row) for row in rows]

    async def list_batches_for_guild(
        self,
        guild_id: int,
        *,
        limit: int = 100,
    ) -> list[AIAnalysisBatch]:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT id, guild_id, channel_id, queue_name, source_batch_id,
                       start_message_at, end_message_at, message_count, status,
                       trigger_type, attempt_count, rq_job_id, log_message_id, error_type,
                       error_message, processing_started_at, finished_at,
                       processed_at, updated_at, created_at
                FROM ai_analysis_batch
                WHERE guild_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (guild_id, limit),
            )
            rows = await cursor.fetchall()

        return [self._hydrate_batch(row) for row in rows]

    async def list_processing_batches_started_before(
        self,
        cutoff: datetime,
        *,
        queue_name: str | None = None,
        limit: int = 100,
    ) -> list[AIAnalysisBatch]:
        queue_filter = " AND queue_name = ?" if queue_name is not None else ""
        params: list[object] = [self._serialize_datetime(cutoff)]
        if queue_name is not None:
            params.append(queue_name)
        params.append(limit)

        async with self._database.connect() as connection:
            cursor = await connection.execute(
                f"""
                SELECT id, guild_id, channel_id, queue_name, source_batch_id,
                       start_message_at, end_message_at, message_count, status,
                       trigger_type, attempt_count, rq_job_id, log_message_id, error_type,
                       error_message, processing_started_at, finished_at,
                       processed_at, updated_at, created_at
                FROM ai_analysis_batch
                WHERE status = 'processing'
                  AND processing_started_at IS NOT NULL
                  AND processing_started_at < ?
                  {queue_filter}
                ORDER BY processing_started_at ASC
                LIMIT ?
                """,
                tuple(params),
            )
            rows = await cursor.fetchall()

        return [self._hydrate_batch(row) for row in rows]

    async def has_inflight_batch_for_channel(
        self,
        guild_id: int,
        channel_id: int,
    ) -> bool:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT 1
                FROM ai_analysis_batch
                WHERE guild_id = ?
                  AND channel_id = ?
                  AND status IN ('pending', 'processing')
                LIMIT 1
                """,
                (guild_id, channel_id),
            )
            row = await cursor.fetchone()

        return row is not None

    async def delete_batch(self, batch_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                DELETE FROM ai_analysis_batch
                WHERE id = ?
                """,
                (batch_id,),
            )
            await connection.commit()

    async def set_batch_job_id(self, batch_id: int, rq_job_id: str) -> None:
        await self._update_batch_status(batch_id, status="pending", rq_job_id=rq_job_id)

    async def set_batch_log_message_id(self, batch_id: int, log_message_id: str) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_batch
                SET log_message_id = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (log_message_id, batch_id),
            )
            await connection.commit()

    async def mark_batch_processing(self, batch_id: int) -> None:
        await self._update_batch_status(
            batch_id,
            status="processing",
            error_type=None,
            error_message=None,
            processing_started_at=datetime.now(UTC),
            increment_attempt_count=True,
        )

    async def mark_batch_processed(self, batch_id: int) -> None:
        finished_at = datetime.now(UTC)
        await self._update_batch_status(
            batch_id,
            status="processed",
            error_type=None,
            error_message=None,
            finished_at=finished_at,
            processed_at=finished_at,
        )

    async def mark_batch_failed(
        self,
        batch_id: int,
        error_message: str,
        *,
        error_type: str | None = None,
    ) -> None:
        await self._update_batch_status(
            batch_id,
            status="failed",
            error_type=error_type,
            error_message=error_message,
            finished_at=datetime.now(UTC),
        )

    async def _update_batch_status(
        self,
        batch_id: int,
        *,
        status: BatchStatus,
        rq_job_id: str | None = None,
        error_type: str | None = None,
        error_message: str | None = None,
        processing_started_at: datetime | None = None,
        finished_at: datetime | None = None,
        processed_at: datetime | None = None,
        increment_attempt_count: bool = False,
    ) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_batch
                SET status = ?,
                    rq_job_id = COALESCE(?, rq_job_id),
                    error_type = ?,
                    error_message = ?,
                    processing_started_at = COALESCE(?, processing_started_at),
                    finished_at = ?,
                    processed_at = ?,
                    attempt_count = attempt_count + ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    status,
                    rq_job_id,
                    error_type,
                    error_message,
                    self._serialize_datetime(processing_started_at),
                    self._serialize_datetime(finished_at),
                    self._serialize_datetime(processed_at),
                    1 if increment_attempt_count else 0,
                    batch_id,
                ),
            )
            await connection.commit()
