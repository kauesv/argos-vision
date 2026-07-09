from __future__ import annotations

from datetime import datetime

from domain.models import AIAnalysisChannelConfig

from repositories.base import BaseRepository


class ChannelRepository(BaseRepository):
    @classmethod
    def _hydrate_channel_config(cls, row) -> AIAnalysisChannelConfig:
        return AIAnalysisChannelConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            collection_minutes=row["collection_minutes"],
            last_message_at=cls._parse_datetime(row["last_message_at"]),
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def upsert_channel_config(
        self,
        config: AIAnalysisChannelConfig,
    ) -> AIAnalysisChannelConfig:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                INSERT INTO ai_analysis_channel_config (
                    guild_id,
                    channel_id,
                    collection_minutes,
                    last_message_at,
                    deleted_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, channel_id) DO UPDATE SET
                    collection_minutes = excluded.collection_minutes,
                    last_message_at = excluded.last_message_at,
                    deleted_at = excluded.deleted_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    config.guild_id,
                    config.channel_id,
                    config.collection_minutes,
                    self._serialize_datetime(config.last_message_at),
                    self._serialize_datetime(config.deleted_at),
                ),
            )
            await connection.commit()

        persisted = await self.get_channel_config(
            config.guild_id,
            config.channel_id,
            include_deleted=True,
        )
        if persisted is None:
            raise LookupError(
                f"Channel config {config.guild_id}/{config.channel_id} was not persisted."
            )
        return persisted

    async def get_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisChannelConfig | None:
        query = """
            SELECT id, guild_id, channel_id, collection_minutes, last_message_at, deleted_at, updated_at, created_at
            FROM ai_analysis_channel_config
            WHERE guild_id = ? AND channel_id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, channel_id))
            row = await cursor.fetchone()

        return self._hydrate_channel_config(row) if row else None

    async def list_channel_configs(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisChannelConfig]:
        query = """
            SELECT id, guild_id, channel_id, collection_minutes, last_message_at, deleted_at, updated_at, created_at
            FROM ai_analysis_channel_config
        """
        clauses: list[str] = []
        params: list[int] = []
        if guild_id is not None:
            clauses.append("guild_id = ?")
            params.append(guild_id)
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY guild_id, channel_id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_channel_config(row) for row in rows]

    async def soft_delete_channel_config(self, guild_id: int, channel_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_channel_config
                SET deleted_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND channel_id = ? AND deleted_at IS NULL
                """,
                (guild_id, channel_id),
            )
            await connection.commit()

    async def touch_last_message_at(
        self,
        guild_id: int,
        channel_id: int,
        last_message_at: datetime,
    ) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_channel_config
                SET last_message_at = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND channel_id = ? AND deleted_at IS NULL
                  AND (last_message_at IS NULL OR last_message_at < ?)
                """,
                (
                    self._serialize_datetime(last_message_at),
                    guild_id,
                    channel_id,
                    self._serialize_datetime(last_message_at),
                ),
            )
            await connection.commit()
