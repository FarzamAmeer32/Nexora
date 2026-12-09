"""Environment-based configuration. All secrets come from env vars, never code."""
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Nexora"
    app_env: str = Field(default="development", description="development | test | production")
    app_version: str = "0.2.0"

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

    # Encrypts connector passwords and API keys at rest. Must be set outside development.
    connector_secret_key: SecretStr = SecretStr("change-me-connector-secret-key")
    connector_timeout_seconds: float = 10.0
    sync_max_records_per_dataset: int = 5000
    discovery_sample_size: int = 200

    # Optional: pre-fill the demo connectors from these values in the development seed.
    seed_demo_connectors: bool = False
    customers_db_host: str | None = None
    customers_db_port: int = 5432
    customers_db_name: str | None = None
    customers_db_schema: str = "public"
    customers_db_user: str | None = None
    customers_db_password: SecretStr | None = None
    orders_mongo_host: str | None = None
    orders_mongo_port: int = 27017
    orders_mongo_db: str | None = None
    orders_mongo_user: str | None = None
    orders_mongo_password: SecretStr | None = None
    invoice_api_base_url: str | None = None
    invoice_api_key: SecretStr | None = None

    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
