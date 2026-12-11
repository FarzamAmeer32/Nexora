"""Environment-based configuration. All secrets come from env vars, never code."""
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Empty values (e.g. CONNECTOR_REQUIRE_TLS=) mean "use the default".
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore",
                                      env_ignore_empty=True)

    app_name: str = "Nexora"
    app_env: str = Field(default="development", description="development | test | production")
    app_version: str = "1.0.0"

    database_url: str = "postgresql+psycopg://nexora:nexora@localhost:5432/nexora_platform"

    jwt_secret: SecretStr = SecretStr("change-me-in-env")
    jwt_algorithm: str = "HS256"
    # Short-lived access tokens; the browser renews them with a rotating refresh token
    # held in an HttpOnly cookie. Each sign-in is a server-side session that can be revoked.
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    refresh_cookie_name: str = "nexora_refresh"
    # None = Secure cookies everywhere except development and test.
    cookie_secure: bool | None = None
    # Sign-in lockout after repeated failures.
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    cors_origins: str = "http://localhost:5173,http://localhost:8080"

    # Development seed users. Only used by scripts/seed.py.
    seed_admin_email: str = "admin@nexora.local"
    seed_admin_password: SecretStr = SecretStr("ChangeMe!Admin1")
    seed_manager_email: str = "manager@nexora.local"
    seed_manager_password: SecretStr = SecretStr("ChangeMe!Manager1")

    # Encrypts connector passwords and API keys at rest. Must be set outside development.
    connector_secret_key: SecretStr = SecretStr("change-me-connector-secret-key")
    # Old keys, comma-separated, still accepted for decryption during a key rotation.
    connector_secret_key_previous: SecretStr | None = None
    # Hosts connectors may reach: names, *.suffix wildcards or CIDR ranges, comma-separated.
    # Empty = any host (allowed in development only). Cloud metadata addresses are always blocked.
    connector_allowed_hosts: str = ""
    # None = required everywhere except development and test.
    connector_require_tls: bool | None = None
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

    # LLM used by the agent. "mock" is deterministic and needs no key; "xai" calls Grok.
    llm_provider: str = Field(default="mock", description="mock | xai")
    llm_model: str = "grok-4"
    llm_base_url: str = "https://api.x.ai/v1"
    llm_api_key: SecretStr | None = None
    llm_temperature: float = 0.0
    llm_max_tokens: int = 1024
    llm_timeout_seconds: float = 30.0

    # Agent and MCP tool limits.
    agent_max_tool_calls: int = 12
    mcp_tool_max_limit: int = 500
    mcp_http_enabled: bool = True
    # Invoice statuses that count as "unpaid" (money still owed), compared case-insensitively.
    unpaid_invoice_statuses: str = "unpaid,overdue,partially_paid"

    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_dev_or_test(self) -> bool:
        return self.app_env in ("development", "test")

    @property
    def secure_cookies(self) -> bool:
        return (not self.is_dev_or_test) if self.cookie_secure is None else self.cookie_secure

    @property
    def tls_required(self) -> bool:
        return (not self.is_dev_or_test) if self.connector_require_tls is None else self.connector_require_tls

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.connector_allowed_hosts.split(",") if h.strip()]

    def production_problems(self) -> list[str]:
        """Settings that are unsafe outside development. The app refuses to start in production if any are found."""
        problems = []
        weak = {"change-me-in-env", "change-me-connector-secret-key"}
        if self.jwt_secret.get_secret_value() in weak or len(self.jwt_secret.get_secret_value()) < 32:
            problems.append("JWT_SECRET must be a random value of at least 32 characters.")
        if self.connector_secret_key.get_secret_value() in weak or len(self.connector_secret_key.get_secret_value()) < 32:
            problems.append("CONNECTOR_SECRET_KEY must be a random value of at least 32 characters.")
        if not self.allowed_host_list:
            problems.append("CONNECTOR_ALLOWED_HOSTS must list the hosts connectors may reach.")
        if self.cookie_secure is False:
            problems.append("COOKIE_SECURE cannot be false in production.")
        if self.seed_demo_connectors:
            problems.append("SEED_DEMO_CONNECTORS must be false in production.")
        if any(o.startswith("http://") and "localhost" not in o for o in self.cors_origin_list):
            problems.append("CORS_ORIGINS must use https in production.")
        return problems

    @property
    def unpaid_status_set(self) -> set[str]:
        return {v.strip().lower() for v in self.unpaid_invoice_statuses.split(",") if v.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
