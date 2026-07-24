import asyncio
import logging
from typing import Any

from langchain_core.tracers.langchain import wait_for_all_tracers

from bot_discord.integrations.discord.rest.action_executor import DiscordActionExecutor
from bot_discord.integrations.discord.log_clients import RestDiscordLogClient
from config import get_settings
from database.connection import Database
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.ai_analysis_logging import AIAnalysisLogService
from services.llms.ai_analysis import AIAnalysisService
from workers.ai_analysis_actions import execute_violation_actions


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    return status_code == 429 or "status code: 429" in str(exc)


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
            logging.info(
                "[ai_analysis_worker] enviando batch para IA "
                "batch=%s guild=%s channel=%s messages=%s rules=%s rule_ids=%s",
                batch_id,
                batch.guild_id,
                batch.channel_id,
                messages_count,
                len(rules),
                rule_ids,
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

            logging.info(
                "[ai_analysis_worker] resultado do agente "
                "batch=%s violations=%s violation_rule_ids=%s result=%s",
                batch_id,
                len(result.violations),
                violation_rule_ids,
                result.model_dump_json(indent=2, ensure_ascii=False),
            )
            await log_service.batch_result_received(
                batch,
                violations_count=len(result.violations),
                violation_rule_ids=violation_rule_ids,
            )

            await execute_violation_actions(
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
                logging.warning(
                    "[ai_analysis_worker] rate limit durante processamento "
                    "batch=%s guild=%s channel=%s provider=%s model=%s "
                    "error_type=%s error=%s",
                    batch_id,
                    guild_id,
                    channel_id,
                    provider,
                    model,
                    type(exc).__name__,
                    exc,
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
