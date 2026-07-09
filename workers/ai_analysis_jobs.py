from __future__ import annotations

import asyncio
from typing import Any

from config import get_settings
from database.connection import Database
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository


def process_ai_analysis_batch(batch_id: int, payload: dict[str, Any]) -> None:
    settings = get_settings()
    repository = AiAnalysisRepository(Database(settings.sqlite_path))
    batch = None

    try:
        asyncio.run(repository.mark_batch_processing(batch_id))
        batch = asyncio.run(repository.get_batch(batch_id))
        if batch is None:
            raise LookupError(f"Batch {batch_id} nao encontrado para processamento.")

        contents = [
            message["content"]
            for message in payload.get("messages", [])
            if message.get("content")
        ]
        print(
            "[ai_analysis_worker] pegou o conteudo "
            f"{contents or ['<sem texto>']} do batch={batch_id}"
        )

        asyncio.run(repository.mark_batch_processed(batch_id))
        if batch.end_message_at is not None:
            asyncio.run(
                repository.touch_last_message_at(
                    batch.guild_id,
                    batch.channel_id,
                    batch.end_message_at,
                )
            )
    except Exception as exc:
        asyncio.run(
            repository.mark_batch_failed(
                batch_id,
                str(exc),
                error_type=type(exc).__name__,
            )
        )
        raise
