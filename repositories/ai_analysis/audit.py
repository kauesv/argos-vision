from domain.models import AIAnalysisLogChannelConfig

from repositories.base import BaseRepository


class AuditRepository(BaseRepository):
    @classmethod
    def _hydrate_log_channel_config(cls, row) -> AIAnalysisLogChannelConfig:
        return AIAnalysisLogChannelConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            log_type=row["log_type"],
            is_enabled=row["is_enabled"],
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def upsert_log_channel_config(
        self,
        config: AIAnalysisLogChannelConfig,
    ) -> AIAnalysisLogChannelConfig:
        async with self._database.connect() as connection:
            if config.log_type == "message_batches":
                await connection.execute(
                    """
                    UPDATE ai_analysis_log_channel_config
                    SET is_enabled = FALSE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = ? AND log_type = ? AND deleted_at IS NULL
                    """,
                    (config.guild_id, config.log_type),
                )
            await connection.execute(
                """
                INSERT INTO ai_analysis_log_channel_config (
                    guild_id,
                    channel_id,
                    log_type,
                    is_enabled,
                    deleted_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, channel_id, log_type) DO UPDATE SET
                    log_type = excluded.log_type,
                    is_enabled = excluded.is_enabled,
                    deleted_at = excluded.deleted_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    config.guild_id,
                    config.channel_id,
                    config.log_type,
                    config.is_enabled,
                    self._serialize_datetime(config.deleted_at),
                ),
            )
            await connection.commit()

        persisted = await self.get_log_channel_config(
            config.guild_id,
            config.channel_id,
            config.log_type,
            include_deleted=True,
        )
        if persisted is None:
            raise LookupError(
                f"Log channel config {config.guild_id}/{config.channel_id} was not persisted."
            )
        return persisted

    async def get_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisLogChannelConfig | None:
        query = """
            SELECT id, guild_id, channel_id, log_type, is_enabled,
                   deleted_at, updated_at, created_at
            FROM ai_analysis_log_channel_config
            WHERE guild_id = ? AND channel_id = ? AND log_type = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL AND is_enabled = TRUE"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, channel_id, log_type))
            row = await cursor.fetchone()

        return self._hydrate_log_channel_config(row) if row else None

    async def list_log_channel_configs(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisLogChannelConfig]:
        query = """
            SELECT id, guild_id, channel_id, log_type, is_enabled,
                   deleted_at, updated_at, created_at
            FROM ai_analysis_log_channel_config
        """
        clauses: list[str] = []
        params: list[int] = []
        if guild_id is not None:
            clauses.append("guild_id = ?")
            params.append(guild_id)
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
            clauses.append("is_enabled = TRUE")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY guild_id, channel_id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_log_channel_config(row) for row in rows]

    async def soft_delete_log_channel_config(
        self,
        guild_id: int,
        channel_id: int,
        log_type: str,
    ) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_log_channel_config
                SET is_enabled = FALSE,
                    deleted_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND channel_id = ? AND log_type = ? AND deleted_at IS NULL
                """,
                (guild_id, channel_id, log_type),
            )
            await connection.commit()
