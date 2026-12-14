from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IPHUB_", env_file=".env", extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+asyncpg://iphub:iphub@localhost:5432/ip_hub"
    redis_url: str | None = None
    token_secret: SecretStr = Field(min_length=32)
    token_ttl_seconds: int = Field(default=3600, ge=60)
    storage_dir: Path = Path("storage")
    max_evidence_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    deadline_horizon_days: int = Field(default=90, ge=1)
    docket_scan_seconds: float = Field(default=3600.0, gt=0)
    watch_threshold: float = Field(default=0.6, ge=0, le=1)

    @property
    def celery_broker(self) -> str:
        return self.redis_url or "memory://"

    @property
    def docs_enabled(self) -> bool:
        return self.app_env != "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
