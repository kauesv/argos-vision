from domain.models import AIAnalysisModelConfig, AIAnalysisProviderConfig

from repositories.base import BaseRepository
from utils.crypto import decrypt_secret, encrypt_secret


class ProviderRepository(BaseRepository):
    @classmethod
    def _hydrate_provider_config(cls, row) -> AIAnalysisProviderConfig:
        return AIAnalysisProviderConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            organization=row["organization"],
            api_key=decrypt_secret(row["api_key"]),
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    @classmethod
    def _hydrate_model_config(cls, row) -> AIAnalysisModelConfig:
        return AIAnalysisModelConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            provider_config_id=row["provider_config_id"],
            organization=row["organization"],
            model=row["model"],
            api_key=decrypt_secret(row["api_key"]),
            is_enabled=row["is_enabled"],
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    @staticmethod
    def _select_model_config_sql() -> str:
        return """
            SELECT
                model_config.id AS id,
                model_config.guild_id AS guild_id,
                provider_config.id AS provider_config_id,
                provider_config.organization AS organization,
                model_config.model AS model,
                provider_config.api_key AS api_key,
                model_config.is_enabled AS is_enabled,
                model_config.deleted_at AS deleted_at,
                model_config.updated_at AS updated_at,
                model_config.created_at AS created_at
            FROM ai_analysis_model_config model_config
            JOIN ai_analysis_provider_config provider_config
                ON provider_config.id = model_config.provider_config_id
        """

    async def _upsert_provider_config(
        self,
        *,
        guild_id: int,
        organization: str,
        api_key: str,
    ) -> int:
        encrypted_api_key = encrypt_secret(api_key)
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                INSERT INTO ai_analysis_provider_config (
                    guild_id,
                    organization,
                    api_key,
                    deleted_at
                )
                VALUES (?, ?, ?, NULL)
                ON CONFLICT(guild_id, organization) DO UPDATE SET
                    api_key = excluded.api_key,
                    deleted_at = NULL,
                    updated_at = CURRENT_TIMESTAMP
                RETURNING id
                """,
                (guild_id, organization, encrypted_api_key),
            )
            row = await cursor.fetchone()
            await connection.commit()

        if row is None:
            raise LookupError(f"Provider config {guild_id}/{organization} was not persisted.")
        return int(row["id"])

    async def upsert_provider_config(
        self,
        config: AIAnalysisProviderConfig,
    ) -> AIAnalysisProviderConfig:
        provider_config_id = await self._upsert_provider_config(
            guild_id=config.guild_id,
            organization=config.organization,
            api_key=config.api_key,
        )
        persisted = await self.get_provider_config_by_id(config.guild_id, provider_config_id)
        if persisted is None:
            raise LookupError(f"Provider config {config.guild_id}/{config.organization} was not persisted.")
        return persisted

    async def get_provider_config_by_id(
        self,
        guild_id: int,
        provider_config_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisProviderConfig | None:
        query = """
            SELECT id, guild_id, organization, api_key, deleted_at, updated_at, created_at
            FROM ai_analysis_provider_config
            WHERE guild_id = ? AND id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, provider_config_id))
            row = await cursor.fetchone()

        return self._hydrate_provider_config(row) if row else None

    async def get_provider_config(
        self,
        guild_id: int,
        organization: str,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisProviderConfig | None:
        query = """
            SELECT id, guild_id, organization, api_key, deleted_at, updated_at, created_at
            FROM ai_analysis_provider_config
            WHERE guild_id = ? AND organization = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, organization))
            row = await cursor.fetchone()

        return self._hydrate_provider_config(row) if row else None

    async def list_provider_configs(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisProviderConfig]:
        query = """
            SELECT id, guild_id, organization, api_key, deleted_at, updated_at, created_at
            FROM ai_analysis_provider_config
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
        query += " ORDER BY guild_id, organization, id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_provider_config(row) for row in rows]

    async def get_provider_config_api_key(
        self,
        guild_id: int,
        organization: str,
    ) -> str | None:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT api_key
                FROM ai_analysis_provider_config
                WHERE guild_id = ? AND organization = ? AND deleted_at IS NULL
                """,
                (guild_id, organization),
            )
            row = await cursor.fetchone()

        return decrypt_secret(row["api_key"]) if row else None

    async def get_model_config(
        self,
        guild_id: int,
        organization: str,
        model: str,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisModelConfig | None:
        query = self._select_model_config_sql() + """
            WHERE model_config.guild_id = ?
              AND provider_config.organization = ?
              AND model_config.model = ?
        """
        if not include_deleted:
            query += " AND model_config.deleted_at IS NULL AND provider_config.deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, organization, model))
            row = await cursor.fetchone()

        return self._hydrate_model_config(row) if row else None

    async def upsert_model_config(
        self,
        config: AIAnalysisModelConfig,
    ) -> AIAnalysisModelConfig:
        existing = await self.get_model_config(
            config.guild_id,
            config.organization,
            config.model,
        )
        if existing is not None and existing.id != config.id:
            raise ValueError("Ja existe um modelo ativo com esse nome para este provider.")

        provider_config_id = await self._upsert_provider_config(
            guild_id=config.guild_id,
            organization=config.organization,
            api_key=config.api_key,
        )

        async with self._database.connect() as connection:
            if config.is_enabled:
                await connection.execute(
                    """
                    UPDATE ai_analysis_model_config
                    SET is_enabled = FALSE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = ? AND deleted_at IS NULL
                    """,
                    (config.guild_id,),
                )

            if config.id is None:
                cursor = await connection.execute(
                    """
                    INSERT INTO ai_analysis_model_config (
                        guild_id,
                        provider_config_id,
                        model,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    (
                        config.guild_id,
                        provider_config_id,
                        config.model,
                        config.is_enabled,
                        self._serialize_datetime(config.deleted_at),
                    ),
                )
                row = await cursor.fetchone()
                model_id = int(row["id"]) if row else None
            else:
                await connection.execute(
                    """
                    UPDATE ai_analysis_model_config
                    SET provider_config_id = ?,
                        model = ?,
                        is_enabled = ?,
                        deleted_at = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = ? AND id = ? AND deleted_at IS NULL
                    """,
                    (
                        provider_config_id,
                        config.model,
                        config.is_enabled,
                        self._serialize_datetime(config.deleted_at),
                        config.guild_id,
                        config.id,
                    ),
                )
                model_id = config.id

            await connection.commit()

        if model_id is None:
            raise LookupError(
                f"Model config {config.guild_id}/{config.organization}/{config.model} was not persisted."
            )

        persisted = await self.get_model_config_by_id(
            config.guild_id,
            model_id,
            include_deleted=True,
        )
        if persisted is None:
            raise LookupError(f"Model config {config.guild_id}/{model_id} was not persisted.")
        return persisted

    async def get_model_config_by_id(
        self,
        guild_id: int,
        model_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisModelConfig | None:
        query = self._select_model_config_sql() + """
            WHERE model_config.guild_id = ? AND model_config.id = ?
        """
        if not include_deleted:
            query += " AND model_config.deleted_at IS NULL AND provider_config.deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, model_id))
            row = await cursor.fetchone()

        return self._hydrate_model_config(row) if row else None

    async def get_enabled_model_config(self, guild_id: int) -> AIAnalysisModelConfig | None:
        query = self._select_model_config_sql() + """
            WHERE model_config.guild_id = ?
              AND model_config.is_enabled = TRUE
              AND model_config.deleted_at IS NULL
              AND provider_config.deleted_at IS NULL
            ORDER BY model_config.updated_at DESC, model_config.id DESC
            LIMIT 1
        """
        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id,))
            row = await cursor.fetchone()

        return self._hydrate_model_config(row) if row else None

    async def set_model_enabled_by_id(
        self,
        guild_id: int,
        model_id: int,
        *,
        is_enabled: bool,
    ) -> AIAnalysisModelConfig | None:
        async with self._database.connect() as connection:
            if is_enabled:
                await connection.execute(
                    """
                    UPDATE ai_analysis_model_config
                    SET is_enabled = FALSE,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = ? AND deleted_at IS NULL
                    """,
                    (guild_id,),
                )

            await connection.execute(
                """
                UPDATE ai_analysis_model_config
                SET is_enabled = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND id = ? AND deleted_at IS NULL
                """,
                (is_enabled, guild_id, model_id),
            )
            await connection.commit()

        return await self.get_model_config_by_id(guild_id, model_id)

    async def list_model_configs(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisModelConfig]:
        query = self._select_model_config_sql()
        clauses: list[str] = []
        params: list[int | str] = []
        if guild_id is not None:
            clauses.append("model_config.guild_id = ?")
            params.append(guild_id)
        if not include_deleted:
            clauses.append("model_config.deleted_at IS NULL")
            clauses.append("provider_config.deleted_at IS NULL")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY model_config.guild_id, provider_config.organization, model_config.model, model_config.id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_model_config(row) for row in rows]

    async def soft_delete_model_config_by_id(self, guild_id: int, model_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_model_config
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND id = ? AND deleted_at IS NULL
                """,
                (guild_id, model_id),
            )
            await connection.commit()
