from __future__ import annotations

from domain.models import AIAnalysisPlatformConfig

from repositories.base import BaseRepository


class PlatformRepository(BaseRepository):
    @classmethod
    def _hydrate_platform_config(cls, row) -> AIAnalysisPlatformConfig:
        return AIAnalysisPlatformConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            organization=row["organization"],
            model=row["model"],
            api_key=row["api_key"],
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def upsert_platform_config(
        self,
        config: AIAnalysisPlatformConfig,
    ) -> AIAnalysisPlatformConfig:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                INSERT INTO ai_analysis_platform_config (
                    guild_id,
                    organization,
                    model,
                    api_key,
                    deleted_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(guild_id, organization) DO UPDATE SET
                    model = excluded.model,
                    api_key = excluded.api_key,
                    deleted_at = excluded.deleted_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    config.guild_id,
                    config.organization,
                    config.model,
                    config.api_key,
                    self._serialize_datetime(config.deleted_at),
                ),
            )
            await connection.commit()

        persisted = await self.get_platform_config(
            config.guild_id,
            config.organization,
            include_deleted=True,
        )
        if persisted is None:
            raise LookupError(
                f"Platform config {config.guild_id}/{config.organization} was not persisted."
            )
        return persisted

    async def get_platform_config(
        self,
        guild_id: int,
        organization: str,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisPlatformConfig | None:
        query = """
            SELECT id, guild_id, organization, model, api_key, deleted_at, updated_at, created_at
            FROM ai_analysis_platform_config
            WHERE guild_id = ? AND organization = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, organization))
            row = await cursor.fetchone()

        return self._hydrate_platform_config(row) if row else None

    async def list_platform_configs(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisPlatformConfig]:
        query = """
            SELECT id, guild_id, organization, model, api_key, deleted_at, updated_at, created_at
            FROM ai_analysis_platform_config
        """
        clauses: list[str] = []
        params: list[int | str] = []
        if guild_id is not None:
            clauses.append("guild_id = ?")
            params.append(guild_id)
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY guild_id, organization"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_platform_config(row) for row in rows]

    async def soft_delete_platform_config(self, guild_id: int, organization: str) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_platform_config
                SET deleted_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND organization = ? AND deleted_at IS NULL
                """,
                (guild_id, organization),
            )
            await connection.commit()
