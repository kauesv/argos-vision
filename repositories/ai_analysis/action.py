from domain.models import (
    AIAnalysisActionConfig,
    AIAnalysisRuleAction,
    AIAnalysisRuleActionConfig,
    AIAnalysisRuleConfig,
    AIAnalysisRuleWithActions,
)

from repositories.ai_analysis.rule import RuleRepository
from repositories.base import BaseRepository


class ActionRepository(BaseRepository):
    @classmethod
    def _hydrate_action_config(cls, row) -> AIAnalysisActionConfig:
        return AIAnalysisActionConfig(
            id=row["id"],
            guild_id=row["guild_id"],
            name=row["name"],
            action_type=row["action_type"],
            delete_message_seconds=row["ban_delete_message_seconds"],
            duration_seconds=row["mute_duration_seconds"],
            role_id=row["role_action_role_id"],
            message_template=row["notification_message_template"],
            notification_delivery=row["notification_delivery"] or "channel",
            is_enabled=row["is_enabled"],
            deleted_at=cls._parse_datetime(row["deleted_at"]),
            updated_at=cls._parse_datetime(row["updated_at"]),
            created_at=cls._parse_datetime(row["created_at"]),
        )

    @classmethod
    def _hydrate_rule_action_config(cls, row) -> AIAnalysisRuleActionConfig:
        return AIAnalysisRuleActionConfig(
            id=row["rule_action_id"],
            guild_id=row["rule_action_guild_id"],
            rule_id=row["rule_id"],
            action_id=row["action_id"],
            execution_order=row["execution_order"],
            is_enabled=row["rule_action_is_enabled"],
            deleted_at=cls._parse_datetime(row["rule_action_deleted_at"]),
            updated_at=cls._parse_datetime(row["rule_action_updated_at"]),
            created_at=cls._parse_datetime(row["rule_action_created_at"]),
        )

    async def upsert_action(self, action: AIAnalysisActionConfig) -> AIAnalysisActionConfig:
        async with self._database.connect() as connection:
            if action.id is None:
                cursor = await connection.execute(
                    """
                    INSERT INTO ai_analysis_action_config (
                        guild_id,
                        name,
                        action_type,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    (
                        action.guild_id,
                        action.name,
                        action.action_type,
                        action.is_enabled,
                        self._serialize_datetime(action.deleted_at),
                    ),
                )
                action_id = cursor.lastrowid
            else:
                await connection.execute(
                    """
                    INSERT INTO ai_analysis_action_config (
                        id,
                        guild_id,
                        name,
                        action_type,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        guild_id = excluded.guild_id,
                        name = excluded.name,
                        action_type = excluded.action_type,
                        is_enabled = excluded.is_enabled,
                        deleted_at = excluded.deleted_at,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        action.id,
                        action.guild_id,
                        action.name,
                        action.action_type,
                        action.is_enabled,
                        self._serialize_datetime(action.deleted_at),
                    ),
                )
                action_id = action.id

            await self._replace_specific_action_config(connection, action_id, action)
            await connection.commit()

        persisted = await self.get_action(action_id, include_deleted=True)
        if persisted is None:
            raise LookupError(f"Action config {action_id} was not persisted.")
        return persisted

    async def _replace_specific_action_config(
        self,
        connection,
        action_id: int,
        action: AIAnalysisActionConfig,
    ) -> None:
        for table_name in (
            "ai_analysis_ban_config",
            "ai_analysis_mute_config",
            "ai_analysis_role_action_config",
            "ai_analysis_notification_config",
        ):
            await connection.execute(
                f"DELETE FROM {table_name} WHERE action_id = ?",
                (action_id,),
            )

        if action.action_type == "ban":
            await connection.execute(
                """
                INSERT INTO ai_analysis_ban_config (
                    action_id,
                    guild_id,
                    delete_message_seconds
                )
                VALUES (?, ?, ?)
                """,
                (action_id, action.guild_id, action.delete_message_seconds),
            )
        elif action.action_type == "mute":
            await connection.execute(
                """
                INSERT INTO ai_analysis_mute_config (
                    action_id,
                    guild_id,
                    duration_seconds
                )
                VALUES (?, ?, ?)
                """,
                (action_id, action.guild_id, action.duration_seconds),
            )
        elif action.action_type in {"add_role", "remove_role"}:
            await connection.execute(
                """
                INSERT INTO ai_analysis_role_action_config (
                    action_id,
                    guild_id,
                    role_id
                )
                VALUES (?, ?, ?)
                """,
                (action_id, action.guild_id, action.role_id),
            )
        elif action.action_type == "notification":
            await connection.execute(
                """
                INSERT INTO ai_analysis_notification_config (
                    action_id,
                    guild_id,
                    message_template,
                    delivery
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    action_id,
                    action.guild_id,
                    action.message_template,
                    action.notification_delivery,
                ),
            )

    async def get_action(
        self,
        action_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisActionConfig | None:
        query = """
            SELECT a.id,
                   a.guild_id,
                   a.name,
                   a.action_type,
                   b.delete_message_seconds AS ban_delete_message_seconds,
                   m.duration_seconds AS mute_duration_seconds,
                   ar.role_id AS role_action_role_id,
                   n.message_template AS notification_message_template,
                   n.delivery AS notification_delivery,
                   a.is_enabled,
                   a.deleted_at,
                   a.updated_at,
                   a.created_at
            FROM ai_analysis_action_config a
            LEFT JOIN ai_analysis_ban_config b ON b.action_id = a.id
            LEFT JOIN ai_analysis_mute_config m ON m.action_id = a.id
            LEFT JOIN ai_analysis_role_action_config ar ON ar.action_id = a.id
            LEFT JOIN ai_analysis_notification_config n ON n.action_id = a.id
            WHERE a.id = ?
        """
        if not include_deleted:
            query += " AND a.deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (action_id,))
            row = await cursor.fetchone()

        return self._hydrate_action_config(row) if row else None

    async def list_actions(
        self,
        guild_id: int,
        *,
        include_deleted: bool = False,
    ) -> list[AIAnalysisActionConfig]:
        query = """
            SELECT a.id,
                   a.guild_id,
                   a.name,
                   a.action_type,
                   b.delete_message_seconds AS ban_delete_message_seconds,
                   m.duration_seconds AS mute_duration_seconds,
                   ar.role_id AS role_action_role_id,
                   n.message_template AS notification_message_template,
                   n.delivery AS notification_delivery,
                   a.is_enabled,
                   a.deleted_at,
                   a.updated_at,
                   a.created_at
            FROM ai_analysis_action_config a
            LEFT JOIN ai_analysis_ban_config b ON b.action_id = a.id
            LEFT JOIN ai_analysis_mute_config m ON m.action_id = a.id
            LEFT JOIN ai_analysis_role_action_config ar ON ar.action_id = a.id
            LEFT JOIN ai_analysis_notification_config n ON n.action_id = a.id
            WHERE a.guild_id = ?
        """
        if not include_deleted:
            query += " AND a.deleted_at IS NULL"
        query += " ORDER BY a.id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id,))
            rows = await cursor.fetchall()

        return [self._hydrate_action_config(row) for row in rows]

    async def list_active_rule_ids_for_action(self, guild_id: int, action_id: int) -> list[int]:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT DISTINCT ra.rule_id
                FROM ai_analysis_rule_action ra
                WHERE ra.guild_id = ?
                    AND ra.action_id = ?
                    AND ra.deleted_at IS NULL
                ORDER BY ra.rule_id
                """,
                (guild_id, action_id),
            )
            rows = await cursor.fetchall()

        return [row["rule_id"] for row in rows]

    async def soft_delete_action(self, action_id: int) -> None:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT 1
                FROM ai_analysis_rule_action ra
                WHERE ra.action_id = ?
                    AND ra.deleted_at IS NULL
                LIMIT 1
                """,
                (action_id,),
            )
            if await cursor.fetchone() is not None:
                raise ValueError(
                    "Nao e possivel remover esta acao porque ela ainda esta vinculada a regra ativa."
                )
            await connection.execute(
                """
                UPDATE ai_analysis_action_config
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND deleted_at IS NULL
                """,
                (action_id,),
            )
            for table_name in (
                "ai_analysis_ban_config",
                "ai_analysis_mute_config",
                "ai_analysis_role_action_config",
                "ai_analysis_notification_config",
            ):
                await connection.execute(
                    f"DELETE FROM {table_name} WHERE action_id = ?",
                    (action_id,),
                )
            await connection.commit()

    async def delete_action(self, action_id: int) -> None:
        async with self._database.connect() as connection:
            cursor = await connection.execute(
                """
                SELECT 1
                FROM ai_analysis_rule_action ra
                WHERE ra.action_id = ?
                    AND ra.deleted_at IS NULL
                LIMIT 1
                """,
                (action_id,),
            )
            if await cursor.fetchone() is not None:
                raise ValueError(
                    "Nao e possivel remover esta acao porque ela ainda esta vinculada a regra ativa."
                )
            await connection.execute(
                """
                DELETE FROM ai_analysis_action_config
                WHERE id = ?
                """,
                (action_id,),
            )
            await connection.commit()

    async def upsert_rule_action(
        self,
        rule_action: AIAnalysisRuleActionConfig,
    ) -> AIAnalysisRuleActionConfig:
        async with self._database.connect() as connection:
            if rule_action.id is None:
                cursor = await connection.execute(
                    """
                    INSERT INTO ai_analysis_rule_action (
                        guild_id,
                        rule_id,
                        action_id,
                        execution_order,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    RETURNING id
                    """,
                    (
                        rule_action.guild_id,
                        rule_action.rule_id,
                        rule_action.action_id,
                        rule_action.execution_order,
                        rule_action.is_enabled,
                        self._serialize_datetime(rule_action.deleted_at),
                    ),
                )
                rule_action_id = cursor.lastrowid
            else:
                await connection.execute(
                    """
                    INSERT INTO ai_analysis_rule_action (
                        id,
                        guild_id,
                        rule_id,
                        action_id,
                        execution_order,
                        is_enabled,
                        deleted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        guild_id = excluded.guild_id,
                        rule_id = excluded.rule_id,
                        action_id = excluded.action_id,
                        execution_order = excluded.execution_order,
                        is_enabled = excluded.is_enabled,
                        deleted_at = excluded.deleted_at,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        rule_action.id,
                        rule_action.guild_id,
                        rule_action.rule_id,
                        rule_action.action_id,
                        rule_action.execution_order,
                        rule_action.is_enabled,
                        self._serialize_datetime(rule_action.deleted_at),
                    ),
                )
                rule_action_id = rule_action.id
            await connection.commit()

        persisted = await self.get_rule_action(rule_action_id, include_deleted=True)
        if persisted is None:
            raise LookupError(f"Rule action link {rule_action_id} was not persisted.")
        return persisted

    async def get_rule_action(
        self,
        rule_action_id: int,
        *,
        include_deleted: bool = False,
    ) -> AIAnalysisRuleActionConfig | None:
        query = """
            SELECT id AS rule_action_id,
                   guild_id AS rule_action_guild_id,
                   rule_id,
                   action_id,
                   execution_order,
                   is_enabled AS rule_action_is_enabled,
                   deleted_at AS rule_action_deleted_at,
                   updated_at AS rule_action_updated_at,
                   created_at AS rule_action_created_at
            FROM ai_analysis_rule_action
            WHERE id = ?
        """
        if not include_deleted:
            query += " AND deleted_at IS NULL"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (rule_action_id,))
            row = await cursor.fetchone()

        return self._hydrate_rule_action_config(row) if row else None

    async def list_rule_actions(
        self,
        guild_id: int,
        rule_id: int | None = None,
        *,
        include_disabled: bool = False,
        include_deleted: bool = False,
    ) -> list[AIAnalysisRuleAction]:
        query = """
            SELECT ra.id AS rule_action_id,
                   ra.guild_id AS rule_action_guild_id,
                   ra.rule_id,
                   ra.action_id,
                   ra.execution_order,
                   ra.is_enabled AS rule_action_is_enabled,
                   ra.deleted_at AS rule_action_deleted_at,
                   ra.updated_at AS rule_action_updated_at,
                   ra.created_at AS rule_action_created_at,
                   a.id,
                   a.guild_id,
                   a.name,
                   a.action_type,
                   b.delete_message_seconds AS ban_delete_message_seconds,
                   m.duration_seconds AS mute_duration_seconds,
                   arc.role_id AS role_action_role_id,
                   n.message_template AS notification_message_template,
                   n.delivery AS notification_delivery,
                   a.is_enabled,
                   a.deleted_at,
                   a.updated_at,
                   a.created_at
            FROM ai_analysis_rule_action ra
            JOIN ai_analysis_action_config a ON a.id = ra.action_id AND a.guild_id = ra.guild_id
            LEFT JOIN ai_analysis_ban_config b ON b.action_id = a.id
            LEFT JOIN ai_analysis_mute_config m ON m.action_id = a.id
            LEFT JOIN ai_analysis_role_action_config arc ON arc.action_id = a.id
            LEFT JOIN ai_analysis_notification_config n ON n.action_id = a.id
            WHERE ra.guild_id = ?
        """
        params: list[int] = [guild_id]
        if rule_id is not None:
            query += " AND ra.rule_id = ?"
            params.append(rule_id)
        if not include_disabled:
            query += " AND ra.is_enabled = TRUE AND a.is_enabled = TRUE"
        if not include_deleted:
            query += " AND ra.deleted_at IS NULL AND a.deleted_at IS NULL"
        query += " ORDER BY ra.rule_id, ra.execution_order, ra.id"

        async with self._database.connect() as connection:
            cursor = await connection.execute(query, tuple(params))
            rows = await cursor.fetchall()

        return [
            AIAnalysisRuleAction(
                rule_action=self._hydrate_rule_action_config(row),
                action=self._hydrate_action_config(row),
            )
            for row in rows
        ]

    async def list_rules_with_actions(
        self,
        guild_id: int,
    ) -> list[AIAnalysisRuleWithActions]:
        rules = await RuleRepository(self._database).list_rules(guild_id)
        return await self._attach_actions_to_rules(guild_id, rules)

    async def list_rules_with_actions_by_ids(
        self,
        guild_id: int,
        rule_ids: list[int],
    ) -> list[AIAnalysisRuleWithActions]:
        unique_rule_ids = list(dict.fromkeys(rule_ids))
        if not unique_rule_ids:
            return []

        query = """
            SELECT id, guild_id, rule_type, violation_description, severity, deleted_at, updated_at, created_at
            FROM ai_analysis_rule_config
            WHERE guild_id = ?
                AND id = ANY(?)
                AND deleted_at IS NULL
            ORDER BY id
        """
        async with self._database.connect() as connection:
            cursor = await connection.execute(query, (guild_id, unique_rule_ids))
            rows = await cursor.fetchall()

        rules = [RuleRepository._hydrate_rule_config(row) for row in rows]
        return await self._attach_actions_to_rules(guild_id, rules)

    async def _attach_actions_to_rules(
        self,
        guild_id: int,
        rules: list[AIAnalysisRuleConfig],
    ) -> list[AIAnalysisRuleWithActions]:
        rule_actions = await self.list_rule_actions(guild_id)
        actions_by_rule: dict[int, list[AIAnalysisRuleAction]] = {}
        for item in rule_actions:
            actions_by_rule.setdefault(item.rule_action.rule_id, []).append(item)

        return [
            AIAnalysisRuleWithActions(
                rule=rule,
                actions=actions_by_rule.get(rule.id or 0, []),
            )
            for rule in rules
        ]

    async def soft_delete_rule_action(self, rule_action_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                UPDATE ai_analysis_rule_action
                SET deleted_at = CURRENT_TIMESTAMP,
                    is_enabled = FALSE,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND deleted_at IS NULL
                """,
                (rule_action_id,),
            )
            await connection.commit()

    async def delete_rule_action(self, rule_action_id: int) -> None:
        async with self._database.connect() as connection:
            await connection.execute(
                """
                DELETE FROM ai_analysis_rule_action
                WHERE id = ?
                """,
                (rule_action_id,),
            )
            await connection.commit()
