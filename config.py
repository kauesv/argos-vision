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
    rq_job_timeout: int = Field(default=300, alias="RQ_JOB_TIMEOUT")
    rq_result_ttl: int = Field(default=172800, alias="RQ_RESULT_TTL")
    rq_failure_ttl: int = Field(default=1209600, alias="RQ_FAILURE_TTL")
    rq_retry_max: int = Field(default=2, alias="RQ_RETRY_MAX")
    rq_job_ttl: int | None = Field(default=1800, alias="RQ_JOB_TTL")

    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    ollama_base_url: str | None = Field(default=None, alias="OLLAMA_BASE_URL")

    langsmith_tracing: bool = Field(default=False, alias="LANGSMITH_TRACING")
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
