from domain.models import Guild

from repositories.base import BaseRepository


class GuildRepository(BaseRepository):
    @classmethod
    def _hydrate_guild(cls, row) -> Guild:
        return Guild(
            id=row["id"],
            name=row["name"],
            owner_id=row["owner_id"],
            url_invite=row["url_invite"],
            url_logo=row["url_logo"],
            count_member=row["count_member"],
            preferred_locale=row["preferred_locale"],
            date_time_created=cls._parse_datetime(row["date_time_created"]),
            is_enabled=bool(row["is_enabled"]),
            ai_analysis_enabled=bool(row["ai_analysis_enabled"]),
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def upsert_guild(self, guild: Guild) -> Guild:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                INSERT INTO guild (
                    id,
                    name,
                    owner_id,
                    url_invite,
                    url_logo,
                    count_member,
                    preferred_locale,
                    date_time_created,
                    is_enabled,
                    ai_analysis_enabled,
                    deleted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    owner_id = excluded.owner_id,
                    url_invite = excluded.url_invite,
                    url_logo = excluded.url_logo,
                    count_member = excluded.count_member,
                    preferred_locale = excluded.preferred_locale,
                    date_time_created = excluded.date_time_created,
                    is_enabled = excluded.is_enabled,
                    ai_analysis_enabled = excluded.ai_analysis_enabled,
                    deleted_at = excluded.deleted_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    guild.id,
                    guild.name,
                    guild.owner_id,
                    guild.url_invite,
                    guild.url_logo,
                    guild.count_member,
                    guild.preferred_locale,
                    self._serialize_datetime(guild.date_time_created),
                    guild.is_enabled,
                    guild.ai_analysis_enabled,
                    self._serialize_datetime(guild.deleted_at),
                ),
            )
            await connection.commit()

        persisted = await self.get_guild(guild.id, include_deleted=True)
        if persisted is None:
            raise LookupError(f"Guild {guild.id} was not persisted.")
        return persisted

    async def get_guild(self, guild_id: int, *, include_deleted: bool = False) -> Guild | None:
        query = """
            SELECT
                id,
                name,
                owner_id,
                url_invite,
                url_logo,
                count_member,
                preferred_locale,
                date_time_created,
                is_enabled,
                ai_analysis_enabled,
                deleted_at,
                updated_at,
                created_at
            FROM guild
            WHERE id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id,))
            row = await cursor.fetchone()

        return self._hydrate_guild(row) if row else None

    async def list_guilds(self, *, include_deleted: bool = False) -> list[Guild]:
        query = """
            SELECT
                id,
                name,
                owner_id,
                url_invite,
                url_logo,
                count_member,
                preferred_locale,
                date_time_created,
                is_enabled,
                ai_analysis_enabled,
                deleted_at,
                updated_at,
                created_at
            FROM guild
        """
        if not include_deleted:
            query += " WHERE deleted_at IS NULL"
        query += " ORDER BY id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query)
            rows = await cursor.fetchall()

        return [self._hydrate_guild(row) for row in rows]

    async def soft_delete_guild(self, guild_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE guild
                SET is_enabled = FALSE,
                    ai_analysis_enabled = FALSE,
                    deleted_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND deleted_at IS NULL
                """,
                (guild_id,),
            )
            await connection.commit()

    async def set_ai_analysis_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> Guild | None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE guild
                SET ai_analysis_enabled = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND deleted_at IS NULL
                """,
                (is_enabled, guild_id),
            )
            await connection.commit()

        return await self.get_guild(guild_id)

    async def set_guild_enabled(
        self,
        guild_id: int,
        *,
        is_enabled: bool,
    ) -> Guild | None:
        async with self._database.connect() as connection:
            if is_enabled:
                await connection.execute(
                    """
                    UPDATE guild
                    SET is_enabled = TRUE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND deleted_at IS NULL
                    """,
                    (guild_id,),
                )
            else:
                await connection.execute(
                    """
                    UPDATE guild
                    SET is_enabled = FALSE,
                        ai_analysis_enabled = FALSE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND deleted_at IS NULL
                    """,
                    (guild_id,),
                )
            await connection.commit()

        return await self.get_guild(guild_id)
