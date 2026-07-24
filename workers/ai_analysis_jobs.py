import asyncio
from typing import Any

from langchain_core.tracers.langchain import wait_for_all_tracers

from bot_discord.integrations.discord.rest.action_executor import (
    DiscordActionError,
    DiscordActionHTTPError,
    DiscordActionExecutor,
)
from bot_discord.integrations.discord.log_clients import RestDiscordLogClient
from bot_discord.integrations.discord.permissions import (
    ACTION_OPERATION_LABELS,
    DiscordPermissionError,
    MODERATION_ACTION_GUILD_PERMISSIONS,
    required_permissions_for_action,
)
from config import get_settings
from database.connection import Database
from domain.models import AIAnalysisActionConfig, AIAnalysisRuleWithActions
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.ai_analysis_logging import AIAnalysisLogService, ActionLogEntry
from services.llms.ai_analysis import AIAnalysisService, AIAnalysisViolation


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    return status_code == 429 or "status code: 429" in str(exc)


def _build_actions_by_rule_id(
    rules: list[AIAnalysisRuleWithActions],
) -> dict[int, list[AIAnalysisActionConfig]]:
    actions_by_rule_id: dict[int, list[AIAnalysisActionConfig]] = {}
    for rule_with_actions in rules:
        rule_id = rule_with_actions.rule.id
        if rule_id is None:
            continue

        sorted_actions = sorted(
            rule_with_actions.actions,
            key=lambda item: (item.rule_action.execution_order, item.rule_action.id or 0),
        )
        actions_by_rule_id[rule_id] = [item.action for item in sorted_actions]
    return actions_by_rule_id


def _build_messages_by_id(payload: dict[str, Any]) -> dict[int, dict[str, Any]]:
    messages_by_id: dict[int, dict[str, Any]] = {}
    for message in payload.get("messages", []):
        if not isinstance(message, dict):
            continue
        message_id = message.get("id")
        if isinstance(message_id, int):
            messages_by_id[message_id] = message
    return messages_by_id


def _valid_violation_message_ids(
    violation: AIAnalysisViolation,
    messages_by_id: dict[int, dict[str, Any]],
) -> list[int]:
    message_ids: list[int] = []
    seen: set[int] = set()
    for message_id in violation.message_ids:
        if message_id in seen:
            continue
        seen.add(message_id)

        message = messages_by_id.get(message_id)
        if message is None:
            continue
        if str(message.get("author_id")) != str(violation.user_id):
            continue
        message_ids.append(message_id)

    if not message_ids:
        raise ValueError(
            "Violacao sem mensagens validas no payload para "
            f"user={violation.user_id} rule={violation.rule_id}."
        )
    return message_ids


def _build_action_reason(
    *,
    batch_id: int,
    action: AIAnalysisActionConfig,
    violation: AIAnalysisViolation,
) -> str:
    return (
        "Argos Vision AI Analysis "
        f"batch={batch_id} action={action.id} rule={violation.rule_id} "
        f"message={violation.message_id}"
    )


def _permission_action_key(action: AIAnalysisActionConfig) -> str:
    if action.action_type == "notification" and action.notification_delivery == "channel":
        return "notification_channel"
    return action.action_type


def _discord_permission_error_for_action(
    action: AIAnalysisActionConfig,
    exc: Exception,
) -> Exception:
    if not isinstance(exc, DiscordActionHTTPError) or exc.status_code != 403:
        return exc

    action_key = _permission_action_key(action)
    return DiscordPermissionError(
        operation=ACTION_OPERATION_LABELS.get(action_key, f"executar {action.action_type}"),
        missing_permissions=list(
            required_permissions_for_action(
                action.action_type,
                delivery=action.notification_delivery,
            )
        ),
    )


async def _ensure_rest_action_permissions(
    executor: DiscordActionExecutor,
    guild_id: int,
    action: AIAnalysisActionConfig,
) -> None:
    action_key = _permission_action_key(action)
    required_guild_permissions = MODERATION_ACTION_GUILD_PERMISSIONS.get(action_key, ())

    if not required_guild_permissions:
        return

    missing_permissions = await executor.bot_missing_guild_permissions(
        guild_id,
        required_guild_permissions,
    )
    if missing_permissions:
        raise DiscordPermissionError(
            operation=ACTION_OPERATION_LABELS.get(action_key, f"executar {action.action_type}"),
            missing_permissions=missing_permissions,
        )

    if action.action_type in {"add_role", "remove_role"}:
        if action.role_id is None:
            raise ValueError(f"Action {action.id} {action.action_type} sem role_id.")
        hierarchy_error = await executor.bot_role_hierarchy_error(guild_id, action.role_id)
        if hierarchy_error:
            raise DiscordPermissionError(
                operation=ACTION_OPERATION_LABELS.get(action_key, f"executar {action.action_type}"),
                reason=hierarchy_error,
            )


def _format_notification_message(
    *,
    action: AIAnalysisActionConfig,
    violation: AIAnalysisViolation,
    guild_id: int,
    channel_id: int,
    message: dict[str, Any] | None,
    reason: str,
) -> str:
    template = (
        action.message_template
        or "{user_mention}, sua mensagem violou a regra: {rule_description}"
    )
    user_name = (
        str(message.get("author") or violation.user_id)
        if message
        else str(violation.user_id)
    )
    values = {
        "guild_id": guild_id,
        "guild_name": str(guild_id),
        "user_id": violation.user_id,
        "user_name": user_name,
        "user_mention": f"<@{violation.user_id}>",
        "channel_id": channel_id,
        "channel_mention": f"<#{channel_id}>",
        "message_id": violation.message_id,
        "message_content": violation.message_content,
        "message_ids": ", ".join(str(message_id) for message_id in violation.message_ids),
        "violation_messages_count": len(violation.message_ids),
        "rule_id": violation.rule_id,
        "rule_type": violation.rule_type,
        "rule_description": violation.violation_description,
        "severity": violation.severity,
        "rationale": violation.rationale,
        "reason": reason,
    }
    try:
        return template.format(**values)
    except (KeyError, ValueError) as exc:
        raise ValueError(f"Template de notification invalido na action {action.id}.") from exc


async def _execute_action(
    *,
    executor: DiscordActionExecutor,
    batch_id: int,
    guild_id: int,
    channel_id: int,
    action: AIAnalysisActionConfig,
    violation: AIAnalysisViolation,
    message: dict[str, Any] | None,
    violation_message_ids: list[int] | None = None,
) -> None:
    reason = _build_action_reason(
        batch_id=batch_id,
        action=action,
        violation=violation,
    )
    await _ensure_rest_action_permissions(executor, guild_id, action)

    if action.action_type == "ban":
        await executor.ban_user(
            guild_id,
            violation.user_id,
            delete_message_seconds=action.delete_message_seconds or 0,
            reason=reason,
        )
    elif action.action_type == "kick":
        await executor.kick_user(
            guild_id,
            violation.user_id,
            reason=reason,
        )
    elif action.action_type == "mute":
        await executor.timeout_user(
            guild_id,
            violation.user_id,
            duration_seconds=action.duration_seconds or 3600,
            reason=reason,
        )
    elif action.action_type == "add_role":
        if action.role_id is None:
            raise ValueError(f"Action {action.id} add_role sem role_id.")
        await executor.add_role(
            guild_id,
            violation.user_id,
            action.role_id,
            reason=reason,
        )
    elif action.action_type == "remove_role":
        if action.role_id is None:
            raise ValueError(f"Action {action.id} remove_role sem role_id.")
        await executor.remove_role(
            guild_id,
            violation.user_id,
            action.role_id,
            reason=reason,
        )
    elif action.action_type == "delete_violation_messages":
        await executor.delete_messages(
            channel_id,
            violation_message_ids or violation.message_ids,
            reason=reason,
        )
    elif action.action_type == "notification":
        content = _format_notification_message(
            action=action,
            violation=violation,
            guild_id=guild_id,
            channel_id=channel_id,
            message=message,
            reason=reason,
        )
        if action.notification_delivery == "dm":
            await executor.send_dm(violation.user_id, content)
        elif action.notification_delivery == "channel":
            await executor.send_channel_message(
                channel_id,
                content,
                allowed_user_mentions=[violation.user_id],
            )
        else:
            raise ValueError(
                f"Action {action.id} notification_delivery invalido: {action.notification_delivery}."
            )
    else:
        raise ValueError(f"Tipo de acao invalido: {action.action_type}.")


async def _execute_violation_actions(
    *,
    executor: DiscordActionExecutor,
    log_service: AIAnalysisLogService,
    batch_id: int,
    guild_id: int,
    channel_id: int,
    violations: list[AIAnalysisViolation],
    rules: list[AIAnalysisRuleWithActions],
    payload: dict[str, Any],
) -> None:
    if not violations:
        return

    actions_by_rule_id = _build_actions_by_rule_id(rules)
    messages_by_id = _build_messages_by_id(payload)
    action_logs_by_user: dict[int, list[ActionLogEntry]] = {}

    for violation in violations:
        actions = actions_by_rule_id.get(violation.rule_id, [])
        if not actions:
            await log_service.failure(
                guild_id=guild_id,
                title="Violacao sem acoes configuradas",
                description="A IA detectou uma violacao, mas nenhuma action ativa esta vinculada a regra.",
                fields=[
                    log_service.field("Batch", batch_id),
                    log_service.field("Canal", f"<#{channel_id}>"),
                    log_service.field("Regra", violation.rule_id),
                    log_service.field("Mensagem", violation.message_id),
                    log_service.field("Usuario", f"<@{violation.user_id}>"),
                    log_service.field("Severidade", violation.severity),
                    log_service.field("Motivo", violation.rationale, inline=False),
                ],
            )
            print(
                "[ai_analysis_worker] violacao sem acoes configuradas "
                f"batch={batch_id} guild={guild_id} channel={channel_id} "
                f"rule={violation.rule_id} message={violation.message_id}"
            )
            continue

        print(
            "[ai_analysis_worker] executando acoes da violacao "
            f"batch={batch_id} guild={guild_id} channel={channel_id} "
            f"rule={violation.rule_id} message={violation.message_id} "
            f"user={violation.user_id} actions={len(actions)}"
        )
        for action in actions:
            violation_message_ids = violation.message_ids
            try:
                violation_message_ids = _valid_violation_message_ids(
                    violation,
                    messages_by_id,
                )
                await _execute_action(
                    executor=executor,
                    batch_id=batch_id,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    action=action,
                    violation=violation,
                    message=messages_by_id.get(violation.message_id),
                    violation_message_ids=violation_message_ids,
                )
            except (DiscordActionError, DiscordPermissionError, ValueError) as exc:
                exc = _discord_permission_error_for_action(action, exc)
                await log_service.action_failed(
                    guild_id=guild_id,
                    channel_id=channel_id,
                    batch_id=batch_id,
                    action=action,
                    rule_id=violation.rule_id,
                    message_id=violation.message_id,
                    message_ids=violation_message_ids,
                    user_id=violation.user_id,
                    error=exc,
                    emit_action_log=False,
                )
                action_logs_by_user.setdefault(violation.user_id, []).append(
                    ActionLogEntry(
                        channel_id=channel_id,
                        batch_id=batch_id,
                        action=action,
                        rule_id=violation.rule_id,
                        message_ids=violation_message_ids,
                        user_id=violation.user_id,
                        error=exc,
                    )
                )
                print(
                    "[ai_analysis_worker] falha ao executar acao "
                    f"batch={batch_id} guild={guild_id} channel={channel_id} "
                    f"rule={violation.rule_id} message={violation.message_id} "
                    f"user={violation.user_id} action={action.id} "
                    f"type={action.action_type} error_type={type(exc).__name__} "
                    f"error={exc}"
                )
                continue
            else:
                action_logs_by_user.setdefault(violation.user_id, []).append(
                    ActionLogEntry(
                        channel_id=channel_id,
                        batch_id=batch_id,
                        action=action,
                        rule_id=violation.rule_id,
                        message_ids=violation_message_ids,
                        user_id=violation.user_id,
                    )
                )
                print(
                    "[ai_analysis_worker] acao executada "
                    f"batch={batch_id} rule={violation.rule_id} "
                    f"message={violation.message_id} action={action.id} "
                    f"type={action.action_type}"
                )

    for user_id, entries in action_logs_by_user.items():
        await log_service.actions_processed_for_user(
            guild_id=guild_id,
            user_id=user_id,
            entries=entries,
        )


def process_ai_analysis_batch(batch_id: int, payload: dict[str, Any]) -> None:
    asyncio.run(_process_ai_analysis_batch(batch_id, payload))

async def _process_ai_analysis_batch(batch_id: int, payload: dict[str, Any]) -> None:
    settings = get_settings()
    async with Database(settings.database_url) as database, DiscordActionExecutor(
        settings.discord_token
    ) as discord_executor:
        repository = AiAnalysisRepository.build(database)
        log_service = AIAnalysisLogService(
            repository,
            RestDiscordLogClient(discord_executor),
        )
        batch = None
        payload_with_batch = dict(payload)
        payload_with_batch["batch_id"] = batch_id

        try:
            await repository.batches.mark_batch_processing(batch_id)
            batch = await repository.batches.get_batch(batch_id)
            if batch is None:
                raise LookupError(f"Batch {batch_id} nao encontrado para processamento.")
            await log_service.batch_processing(batch)

            # Obtem as regras vinculadas ao canal do batch com as acoes configuradas.
            rule_ids = await repository.channels.list_rule_ids_for_channel(
                batch.guild_id,
                batch.channel_id,
            )
            rules = await repository.actions.list_rules_with_actions_by_ids(
                batch.guild_id,
                rule_ids,
            )
            if not rules:
                raise ValueError(
                    "Nenhuma regra de IA configurada para "
                    f"guild={batch.guild_id} channel={batch.channel_id}."
            )

            messages_count = len(payload_with_batch.get("messages", []))
            print(
                "[ai_analysis_worker] enviando batch para IA "
                f"batch={batch_id} guild={batch.guild_id} channel={batch.channel_id} "
                f"messages={messages_count} rules={len(rules)} rule_ids={rule_ids}"
            )
            await log_service.batch_sent_to_ai(
                batch,
                messages_count=messages_count,
                rules_count=len(rules),
                rule_ids=rule_ids,
            )

            # Obtem o modelo ativo com os dados do provider.
            model_config = await repository.providers.get_enabled_model_config(batch.guild_id)
            if model_config is None:
                raise ValueError(
                    f"Nenhum modelo de IA ativo configurado para guild={batch.guild_id}."
                )

            ai_analysis_service = AIAnalysisService(model_config=model_config)
            result = await ai_analysis_service.ainvoke(payload_with_batch, rules)
            violation_rule_ids = sorted(
                {violation.rule_id for violation in result.violations}
            )

            print(
                "[ai_analysis_worker] resultado do agente "
                f"batch={batch_id} violations={len(result.violations)} "
                f"violation_rule_ids={violation_rule_ids}: "
                f"{result.model_dump_json(indent=2, ensure_ascii=False)}"
            )
            await log_service.batch_result_received(
                batch,
                violations_count=len(result.violations),
                violation_rule_ids=violation_rule_ids,
            )

            await _execute_violation_actions(
                executor=discord_executor,
                log_service=log_service,
                batch_id=batch_id,
                guild_id=batch.guild_id,
                channel_id=batch.channel_id,
                violations=result.violations,
                rules=rules,
                payload=payload_with_batch,
            )
            await log_service.batch_actions_executed(
                batch,
                violations_count=len(result.violations),
            )

            await repository.batches.mark_batch_processed(batch_id)
            processed_batch = await repository.batches.get_batch(batch_id)
            await log_service.batch_processed(
                processed_batch or batch,
            )
            if batch.end_message_at is not None:
                await repository.channels.touch_last_message_at(
                    batch.guild_id,
                    batch.channel_id,
                    batch.end_message_at,
                )
        except Exception as exc:
            if _is_rate_limit_error(exc):
                guild_id = batch.guild_id if batch is not None else payload.get("guild_id")
                channel_id = batch.channel_id if batch is not None else payload.get("channel_id")
                provider = (
                    model_config.organization
                    if "model_config" in locals() and model_config is not None
                    else None
                )
                model = (
                    model_config.model
                    if "model_config" in locals() and model_config is not None
                    else None
                )
                print(
                    "[ai_analysis_worker] rate limit durante processamento "
                    f"batch={batch_id} guild={guild_id} channel={channel_id} "
                    f"provider={provider} model={model} "
                    f"error_type={type(exc).__name__} error={exc}"
                )
            await repository.batches.mark_batch_failed(
                batch_id,
                str(exc),
                error_type=type(exc).__name__,
            )
            failed_batch = await repository.batches.get_batch(batch_id)
            await log_service.batch_failed(
                failed_batch or batch,
                batch_id=batch_id,
                guild_id=(
                    (failed_batch.guild_id if failed_batch is not None else None)
                    or (batch.guild_id if batch is not None else None)
                    or payload.get("guild_id")
                ),
                channel_id=(
                    (failed_batch.channel_id if failed_batch is not None else None)
                    or (batch.channel_id if batch is not None else None)
                    or payload.get("channel_id")
                ),
                error=exc,
            )
            raise
        finally:
            if settings.langsmith_tracing:
                # LangSmith/LangChain sends traces asynchronously by default.
                # Wait here so the worker does not leave runs pending when the job ends.
                await asyncio.to_thread(wait_for_all_tracers)
