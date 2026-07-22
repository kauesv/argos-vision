from datetime import datetime

from domain.models import AIAnalysisChannelConfig, AIAnalysisChannelRuleConfig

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

    @classmethod
    def _hydrate_channel_rule_config(cls, row) -> AIAnalysisChannelRuleConfig:
        return AIAnalysisChannelRuleConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            channel_id=row["channel_id"],
            rule_id=row["rule_id"],
            is_enabled=bool(row["is_enabled"]),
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
                UPDATE ai_analysis_channel_rule
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND channel_id = ? AND deleted_at IS NULL
                """,
                (guild_id, channel_id),
            )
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

    async def delete_channel_config(self, guild_id: int, channel_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                DELETE FROM ai_analysis_channel_config
                WHERE guild_id = ? AND channel_id = ?
                """,
                (guild_id, channel_id),
            )
            await connection.commit()

    async def upsert_channel_rule_config(
        self,
        config: AIAnalysisChannelRuleConfig,
    ) -> AIAnalysisChannelRuleConfig:
        async with self._database.connect() as connection:
            if config.id is None:
                cursor = await connection.execute(
                    """
                    INSERT INTO ai_analysis_channel_rule (
                        guild_id,
                        channel_id,
                        rule_id,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    (
                        config.guild_id,
                        config.channel_id,
                        config.rule_id,
                        config.is_enabled,
                        self._serialize_datetime(config.deleted_at),
                    ),
                )
                channel_rule_id = cursor.lastrowid
            else:
                await connection.execute(
                    """
                    INSERT INTO ai_analysis_channel_rule (
                        id,
                        guild_id,
                        channel_id,
                        rule_id,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        guild_id = excluded.guild_id,
                        channel_id = excluded.channel_id,
                        rule_id = excluded.rule_id,
                        is_enabled = excluded.is_enabled,
                        deleted_at = excluded.deleted_at,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        config.id,
                        config.guild_id,
                        config.channel_id,
                        config.rule_id,
                        config.is_enabled,
                        self._serialize_datetime(config.deleted_at),
                    ),
                )
                channel_rule_id = config.id
            await connection.commit()

        persisted = await self.get_channel_rule_config(channel_rule_id, include_deleted=True)
        if persisted is None:
            raise LookupError(f"Channel rule link {channel_rule_id} was not persisted.")
        return persisted

    async def get_channel_rule_config(
        self,
        channel_rule_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisChannelRuleConfig | None:
        query = """
            SELECT id, guild_id, channel_id, rule_id, is_enabled, deleted_at, updated_at, created_at
            FROM ai_analysis_channel_rule
            WHERE id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (channel_rule_id,))
            row = await cursor.fetchone()

        return self._hydrate_channel_rule_config(row) if row else None

    async def list_channel_rule_configs(
        self,
        guild_id: int,
        channel_id: int | None = None,
        rule_id: int | None = None,
        *,
        include_disabled: bool = False,
        include_deleted: bool = False,
    ) -> list[AIAnalysisChannelRuleConfig]:
        query = """
            SELECT id, guild_id, channel_id, rule_id, is_enabled, deleted_at, updated_at, created_at
            FROM ai_analysis_channel_rule
            WHERE guild_id = ?
        """
        params: list[int] = [guild_id]
        if channel_id is not None:
            query += " AND channel_id = ?"
            params.append(channel_id)
        if rule_id is not None:
            query += " AND rule_id = ?"
            params.append(rule_id)
        if not include_disabled:
            query += " AND is_enabled = TRUE"
        if not include_deleted:
            query += " AND deleted_at IS NULL"
        query += " ORDER BY channel_id, rule_id, id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_channel_rule_config(row) for row in rows]

    async def list_rule_ids_for_channel(self, guild_id: int, channel_id: int) -> list[int]:
        configs = await self.list_channel_rule_configs(guild_id, channel_id)
        return [config.rule_id for config in configs]

    async def list_channel_ids_for_rule(self, guild_id: int, rule_id: int) -> list[int]:
        configs = await self.list_channel_rule_configs(guild_id, rule_id=rule_id)
        return list(dict.fromkeys(config.channel_id for config in configs))

    async def soft_delete_channel_rule_config(
        self,
        guild_id: int,
        channel_id: int,
        rule_id: int,
    ) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_channel_rule
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND channel_id = ? AND rule_id = ? AND deleted_at IS NULL
                """,
                (guild_id, channel_id, rule_id),
            )
            await connection.commit()

    async def delete_channel_rule_config(
        self,
        guild_id: int,
        channel_id: int,
        rule_id: int,
    ) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                DELETE FROM ai_analysis_channel_rule
                WHERE guild_id = ? AND channel_id = ? AND rule_id = ?
                """,
                (guild_id, channel_id, rule_id),
            )
            await connection.commit()

    async def soft_delete_channel_rules_for_rule(self, guild_id: int, rule_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_channel_rule
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND rule_id = ? AND deleted_at IS NULL
                """,
                (guild_id, rule_id),
            )
            await connection.commit()

    async def delete_channel_rules_for_rule(self, guild_id: int, rule_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                DELETE FROM ai_analysis_channel_rule
                WHERE guild_id = ? AND rule_id = ?
                """,
                (guild_id, rule_id),
            )
            await connection.commit()

    async def replace_channel_rules(
        self,
        *,
        guild_id: int,
        channel_id: int,
        rule_ids: list[int],
    ) -> list[AIAnalysisChannelRuleConfig]:
        unique_rule_ids = list(dict.fromkeys(rule_ids))
        existing_links = await self.list_channel_rule_configs(
            guild_id,
            channel_id,
            include_disabled=True,
        )
        for link in existing_links:
            await self.delete_channel_rule_config(guild_id, channel_id, link.rule_id)

        created: list[AIAnalysisChannelRuleConfig] = []
        for rule_id in unique_rule_ids:
            created.append(
                await self.upsert_channel_rule_config(
                    AIAnalysisChannelRuleConfig(
                        guild_id=guild_id,
                        channel_id=channel_id,
                        rule_id=rule_id,
                    )
                )
            )
        return created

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
