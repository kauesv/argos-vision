from dataclasses import dataclass
from datetime import datetime
from typing import Literal


SeverityLevel = Literal["low", "medium", "high"]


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
