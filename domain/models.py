from dataclasses import dataclass
from datetime import datetime
from typing import Literal


SeverityLevel = Literal["low", "medium", "high"]
BatchStatus = Literal["pending", "processing", "processed", "failed"]
BatchTriggerType = Literal["scheduled", "manual_reprocess", "retry", "unknown"]
RuleActionTypeValue = Literal[
    "ban",
    "kick",
    "add_role",
    "remove_role",
    "delete_violation_messages",
    "notification",
    "mute",
]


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
    is_enabled: bool = True
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisProviderConfig:
    id: int | None = None
    guild_id: int = 0
    organization: str = ""
    api_key: str = ""
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisModelConfig:
    id: int | None = None
    guild_id: int = 0
    provider_config_id: int | None = None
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
class AIAnalysisChannelRuleConfig:
    id: int | None = None
    guild_id: int = 0
    channel_id: int = 0
    rule_id: int = 0
    is_enabled: bool = True
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisRuleConfig:
    id: int | None = None
    guild_id: int = 0
    rule_type: str = ""
    violation_description: str = ""
    severity: SeverityLevel = "medium"
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisActionConfig:
    id: int | None = None
    guild_id: int = 0
    name: str = ""
    action_type: RuleActionTypeValue = "notification"
    delete_message_seconds: int | None = None
    duration_seconds: int | None = None
    role_id: int | None = None
    message_template: str | None = None
    notification_delivery: str = "channel"
    is_enabled: bool = True
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisRuleActionConfig:
    id: int | None = None
    guild_id: int = 0
    rule_id: int = 0
    action_id: int = 0
    execution_order: int = 1
    is_enabled: bool = True
    deleted_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None


@dataclass(slots=True)
class AIAnalysisRuleAction:
    rule_action: AIAnalysisRuleActionConfig
    action: AIAnalysisActionConfig


@dataclass(slots=True)
class AIAnalysisRuleWithActions:
    rule: AIAnalysisRuleConfig
    actions: list[AIAnalysisRuleAction]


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
    log_message_id: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    processing_started_at: datetime | None = None
    finished_at: datetime | None = None
    processed_at: datetime | None = None
    updated_at: datetime | None = None
    created_at: datetime | None = None
