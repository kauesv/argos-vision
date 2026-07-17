from domain.models import AIAnalysisRuleConfig

from repositories.base import BaseRepository


class RuleRepository(BaseRepository):
    @classmethod
    def _hydrate_rule_config(cls, row) -> AIAnalysisRuleConfig:
        return AIAnalysisRuleConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            rule_type=row["rule_type"],
            violation_description=row["violation_description"],
            severity=row["severity"],
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    async def upsert_rule(self, rule: AIAnalysisRuleConfig) -> AIAnalysisRuleConfig:
        async with self._database.connect() as connection:
            if rule.id is None:
                cursor = await connection.execute(
                    """
                    INSERT INTO ai_analysis_rule_config (
                        guild_id,
                        rule_type,
                        violation_description,
                        severity,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    (
                        rule.guild_id,
                        rule.rule_type,
                        rule.violation_description,
                        rule.severity,
                        self._serialize_datetime(rule.deleted_at),
                    ),
                )
                rule_id = cursor.lastrowid
            else:
                await connection.execute(
                    """
                    INSERT INTO ai_analysis_rule_config (
                        id,
                        guild_id,
                        rule_type,
                        violation_description,
                        severity,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        guild_id = excluded.guild_id,
                        rule_type = excluded.rule_type,
                        violation_description = excluded.violation_description,
                        severity = excluded.severity,
                        deleted_at = excluded.deleted_at,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        rule.id,
                        rule.guild_id,
                        rule.rule_type,
                        rule.violation_description,
                        rule.severity,
                        self._serialize_datetime(rule.deleted_at),
                    ),
                )
                rule_id = rule.id
            await connection.commit()

        persisted = await self.get_rule(rule_id, include_deleted=True)
        if persisted is None:
            raise LookupError(f"Rule config {rule_id} was not persisted.")
        return persisted

    async def get_rule(
        self,
        rule_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisRuleConfig | None:
        query = """
            SELECT id, guild_id, rule_type, violation_description, severity, deleted_at, updated_at, created_at
            FROM ai_analysis_rule_config
            WHERE id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (rule_id,))
            row = await cursor.fetchone()

        return self._hydrate_rule_config(row) if row else None

    async def list_rules(
        self,
        guild_id: int | None = None,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisRuleConfig]:
        query = """
            SELECT id, guild_id, rule_type, violation_description, severity, deleted_at, updated_at, created_at
            FROM ai_analysis_rule_config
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
        query += " ORDER BY id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [self._hydrate_rule_config(row) for row in rows]

    async def soft_delete_rule(self, rule_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_rule_action
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE rule_id = ? AND deleted_at IS NULL
                """,
                (rule_id,),
            )
            await connection.execute(
                """
                UPDATE ai_analysis_rule_config
                SET deleted_at = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND deleted_at IS NULL
                """,
                (rule_id,),
            )
            await connection.commit()
