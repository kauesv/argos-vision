import asyncio
from typing import Any

from langchain_core.tracers.langchain import wait_for_all_tracers

from services.llms.ai_analysis import AIAnalysisService
from config import get_settings
from database.connection import Database
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    return status_code == 429 or "status code: 429" in str(exc)


def process_ai_analysis_batch(batch_id: int, payload: dict[str, Any]) -> None:
    asyncio.run(_process_ai_analysis_batch(batch_id, payload))

async def _process_ai_analysis_batch(batch_id: int, payload: dict[str, Any]) -> None:
    settings = get_settings()
    async with Database(settings.database_url) as database:
        repository = AiAnalysisRepository.build(database)
        batch = None
        payload_with_batch = dict(payload)
        payload_with_batch["batch_id"] = batch_id

        try:
            await repository.batches.mark_batch_processing(batch_id)
            batch = await repository.batches.get_batch(batch_id)
            if batch is None:
                raise LookupError(f"Batch {batch_id} nao encontrado para processamento.")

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

            # ACTION

            # RELATORIO - CANAL LOG

            await repository.batches.mark_batch_processed(batch_id)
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
                    "[ai_analysis_worker] rate limit da IA "
                    f"batch={batch_id} guild={guild_id} channel={channel_id} "
                    f"provider={provider} model={model} "
                    f"error_type={type(exc).__name__} error={exc}"
                )
            await repository.batches.mark_batch_failed(
                batch_id,
                str(exc),
                error_type=type(exc).__name__,
            )
            raise
        finally:
            if settings.langsmith_tracing:
                # LangSmith/LangChain sends traces asynchronously by default.
                # Wait here so the worker does not leave runs pending when the job ends.
                await asyncio.to_thread(wait_for_all_tracers)
