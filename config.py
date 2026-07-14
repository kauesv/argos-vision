from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """Configurações da aplicação carregadas e validadas a partir de variáveis ​​de ambiente."""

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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Armazene as configurações em cache para que o processo leia o estado do ambiente apenas uma vez."""

    return Settings()
