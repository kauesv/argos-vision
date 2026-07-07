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
    sqlite_path: str = Field(default="database/data/argos_vision.sqlite3", alias="SQLITE_PATH")

@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Armazene as configurações em cache para que o processo leia o estado do ambiente apenas uma vez."""

    return Settings()
