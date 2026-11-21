"""Application configuration.

All settings come from environment variables (or a local ``.env`` file).
Nothing secret is ever exposed to the browser: the frontend only learns the
public API base URL.

Configuration fails closed (audit finding M2): an unknown ``HARMONY_ENV`` is
rejected, and a production deployment must supply a real signing key. The
development placeholder key is convenient locally and refused in production,
so a forgotten variable cannot silently ship with a publicly known secret.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .rate_limit import LockoutPolicy

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "harmony.db"

DEV_SECRET_KEY = "dev-only-insecure-secret-change-me"
"""Public placeholder. Fine locally, refused outside development and tests."""

DEVELOPMENT_ENVIRONMENTS = {"development", "dev", "test", "testing"}
PRODUCTION_ENVIRONMENTS = {"production", "prod"}
KNOWN_ENVIRONMENTS = DEVELOPMENT_ENVIRONMENTS | PRODUCTION_ENVIRONMENTS

MIN_SECRET_KEY_LENGTH = 32
PLACEHOLDER_SECRET_KEYS = {
    DEV_SECRET_KEY,
    "change-me-to-a-long-random-string",
    "change-me",
    "changeme",
    "secret",
    "password",
    "test-secret-key-not-for-production",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HARMONY_",
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = "development"
    secret_key: str = DEV_SECRET_KEY
    database_url: str = f"sqlite:///{DEFAULT_SQLITE_PATH}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    token_ttl_minutes: int = 480
    private_token_ttl_minutes: int = 20

    # PIN unlock brute-force protection (audit finding H1).
    unlock_max_failures: int = 5
    unlock_ip_max_failures: int = 20
    unlock_lockout_seconds: float = 15.0
    unlock_max_lockout_seconds: float = 900.0
    unlock_window_seconds: float = 900.0

    ai_provider: str = "heuristic"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_api_key: str = ""
    ai_timeout_seconds: float = 45.0

    @field_validator("env")
    @classmethod
    def _validate_env(cls, value: str) -> str:
        normalized = (value or "").strip().lower()
        if normalized not in KNOWN_ENVIRONMENTS:
            raise ValueError(
                f"Unknown HARMONY_ENV {value!r}. Use one of: "
                f"{', '.join(sorted(KNOWN_ENVIRONMENTS))}."
            )
        return normalized

    @model_validator(mode="after")
    def _validate_secret_key(self) -> Settings:
        if not self.is_production:
            return self
        key = (self.secret_key or "").strip()
        problem = None
        if not key:
            problem = "is empty"
        elif key in PLACEHOLDER_SECRET_KEYS or key.lower().startswith("dev-only"):
            problem = "is a development placeholder"
        elif len(key) < MIN_SECRET_KEY_LENGTH:
            problem = f"is shorter than {MIN_SECRET_KEY_LENGTH} characters"
        if problem:
            raise ValueError(
                f"HARMONY_SECRET_KEY {problem}. Generate one with "
                "`python -c 'import secrets; print(secrets.token_urlsafe(48))'` "
                f"and set it in the environment (HARMONY_ENV={self.env})."
            )
        return self

    @property
    def uses_development_secret(self) -> bool:
        key = (self.secret_key or "").strip()
        return not key or key in PLACEHOLDER_SECRET_KEYS or key.lower().startswith("dev-only")

    @property
    def unlock_profile_policy(self) -> LockoutPolicy:
        return self._unlock_policy(self.unlock_max_failures)

    @property
    def unlock_ip_policy(self) -> LockoutPolicy:
        # Deliberately looser: one address can be a household, an office or a
        # proxy, and the per-profile budget is the primary control.
        return self._unlock_policy(self.unlock_ip_max_failures)

    def _unlock_policy(self, max_failures: int) -> LockoutPolicy:
        return LockoutPolicy(
            max_failures=max_failures,
            base_lockout_seconds=self.unlock_lockout_seconds,
            max_lockout_seconds=self.unlock_max_lockout_seconds,
            window_seconds=self.unlock_window_seconds,
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.env in PRODUCTION_ENVIRONMENTS


@lru_cache
def get_settings() -> Settings:
    return Settings()
