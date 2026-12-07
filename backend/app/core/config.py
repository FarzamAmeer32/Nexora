"""Environment-based configuration. All secrets come from env vars, never code."""
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Nexora"
    app_env: str = Field(default="development", description="development | test | production")
    app_version: str = "0.1.0"

    database_url: str = "postgresql+psycopg://nexora:nexora@localhost:5432/nexora_platform"

    jwt_secret: SecretStr = SecretStr("change-me-in-env")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    # Development seed users. Only used by scripts/seed.py.
    seed_admin_email: str = "admin@nexora.local"
    seed_admin_password: SecretStr = SecretStr("ChangeMe!Admin1")
    seed_manager_email: str = "manager@nexora.local"
    seed_manager_password: SecretStr = SecretStr("ChangeMe!Manager1")

    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
