from __future__ import annotations

from dataclasses import dataclass

from infrastructure.queue.service import QueueService
from repositories.ai_analysis.ai_analysis_repository import AiAnalysisRepository
from services.langsmith_usage import LangSmithUsageService


@dataclass(frozen=True, slots=True)
class BotDependencies:
    repository: AiAnalysisRepository
    queue_service: QueueService
    usage_service: LangSmithUsageService
