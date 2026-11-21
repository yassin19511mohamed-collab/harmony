"""Application configuration.

All settings come from environment variables (or a local ``.env`` file).
Nothing secret is ever exposed to the browser: the frontend only learns the
public API base URL.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "harmony.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HARMONY_",
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    secret_key: str = "dev-only-insecure-secret-change-me"
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    token_ttl_minutes: int = 480
    private_token_ttl_minutes: int = 20

    ai_provider: str = "heuristic"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_api_key: str = ""
    ai_timeout_seconds: float = 45.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.env.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
