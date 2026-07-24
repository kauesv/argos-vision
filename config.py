from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded and validated from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    discord_token: str = Field(alias="DISCORD_TOKEN")
    database_url: str = Field(
        default="postgresql://postgres:postgres@postgres:5432/argos_vision",
        alias="DATABASE_URL",
    )

    redis_url: str = Field(default="redis://redis:6379/0", alias="REDIS_URL")
    redis_socket_timeout: float = Field(default=10.0, alias="REDIS_SOCKET_TIMEOUT")
    redis_socket_connect_timeout: float = Field(
        default=10.0,
        alias="REDIS_SOCKET_CONNECT_TIMEOUT",
    )
    redis_health_check_interval: int = Field(
        default=30,
        alias="REDIS_HEALTH_CHECK_INTERVAL",
    )
    rq_job_timeout: int = Field(default=300, alias="RQ_JOB_TIMEOUT")
    rq_result_ttl: int = Field(default=172800, alias="RQ_RESULT_TTL")
    rq_failure_ttl: int = Field(default=1209600, alias="RQ_FAILURE_TTL")
    rq_retry_max: int = Field(default=2, alias="RQ_RETRY_MAX")
    rq_retry_interval_seconds: int = Field(
        default=120,
        alias="RQ_RETRY_INTERVAL_SECONDS",
    )
    rq_job_ttl: int | None = Field(default=1800, alias="RQ_JOB_TTL")
    rq_worker_with_scheduler: bool = Field(default=True, alias="RQ_WORKER_WITH_SCHEDULER")

    api_key_encryption_key: str | None = Field(default=None, alias="API_KEY_ENCRYPTION_KEY")

    langsmith_tracing: bool = Field(default=True, alias="LANGSMITH_TRACING")
    langsmith_endpoint: str | None = Field(default=None, alias="LANGSMITH_ENDPOINT")
    langsmith_api_key: str | None = Field(default=None, alias="LANGSMITH_API_KEY")
    langsmith_project: str | None = Field(default=None, alias="LANGSMITH_PROJECT")
    langchain_callbacks_background: bool = Field(
        default=True,
        alias="LANGCHAIN_CALLBACKS_BACKGROUND",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cache settings so each process reads the environment only once."""

    return Settings()
