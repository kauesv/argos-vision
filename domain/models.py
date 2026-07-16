from dataclasses import dataclass
from datetime import datetime
from typing import Literal


SeverityLevel = Literal["low", "medium", "high"]
BatchStatus = Literal["pending", "processing", "processed", "failed"]
BatchTriggerType = Literal["scheduled", "manual_reprocess", "retry", "unknown"]


@dataclass(slots=True)
class Guild:
    id: int
    name: str
    owner_id: int = 0
    url_invite: str | None = None
    url_logo: str | None = None
    count_member: int | None = None
    preferred_locale: str | None = None
    date_time_created: datetime | None = None
    is_enabled: bool = True
    ai_analysis_enabled: bool = False
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisLogChannelConfig:
    id: int | None = None
    guild_id: int = 0
    channel_id: int = 0
    log_type: str = ""
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisPlatformConfig:
    id: int | None = None
    guild_id: int = 0
    organization: str = ""
    model: str = ""
    api_key: str = ""
    is_enabled: bool = True
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisChannelConfig:
    id: int | None = None
    guild_id: int = 0
    channel_id: int = 0
    collection_minutes: int = 0
    last_message_at: datetime | None = None
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisRuleConfig:
    id: int | None = None
    guild_id: int = 0
    rule_type: str = ""
    violation_description: str = ""
    action_type: str = ""
    severity: SeverityLevel = "medium"
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisBatch:
    id: int | None = None
    guild_id: int = 0
    channel_id: int = 0
    queue_name: str | None = None
    source_batch_id: int | None = None
    start_message_at: datetime | None = None
    end_message_at: datetime | None = None
    message_count: int = 0
    status: BatchStatus = "pending"
    trigger_type: BatchTriggerType = "unknown"
    attempt_count: int = 0
    rq_job_id: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    processing_started_at: datetime | None = None
    finished_at: datetime | None = None
    processed_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None
