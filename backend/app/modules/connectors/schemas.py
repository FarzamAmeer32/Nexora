from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlparse
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.models import ConnectorStatus, ConnectorType


class ConnectorAction(BaseModel):
    key: str
    label: str
    enabled: bool
    reason: str | None = None


class ConnectorStats(BaseModel):
    datasets: int = 0
    records: int = 0
    valid_records: int = 0
    invalid_records: int = 0
    approved_mappings: int = 0
    pending_mappings: int = 0


class ConnectorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    type: ConnectorType
    description: str
    status: ConnectorStatus
    status_message: str | None
    last_tested_at: datetime | None
    last_synced_at: datetime | None
    settings: dict
    secrets_set: list[str] = []
    actions: list[ConnectorAction] = []
    stats: ConnectorStats = ConnectorStats()


class ConnectorStatusOut(BaseModel):
    id: uuid.UUID
    status: ConnectorStatus
    status_message: str | None
    last_tested_at: datetime | None
    last_synced_at: datetime | None
    healthy: bool


# -- Configuration bodies (one per connector type) ------------------------------------

_HOST = r"^[A-Za-z0-9.\-_]+$"
_IDENT = r"^[A-Za-z_][A-Za-z0-9_$\-]*$"


class PostgresSettings(BaseModel):
    host: str = Field(min_length=1, max_length=255, pattern=_HOST)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=63, pattern=_IDENT)
    username: str = Field(min_length=1, max_length=63)
    schema_: str = Field(default="public", alias="schema", min_length=1, max_length=63, pattern=_IDENT)
    sslmode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    timeout_seconds: float = Field(default=10, ge=1, le=60)

    model_config = ConfigDict(populate_by_name=True)


class MongoSettings(BaseModel):
    host: str = Field(min_length=1, max_length=255, pattern=_HOST)
    port: int = Field(default=27017, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=63, pattern=r"^[^/\\. \"$]+$")
    username: str | None = Field(default=None, max_length=100)
    auth_source: str | None = Field(default=None, max_length=63)
    tls: bool = False
    timeout_seconds: float = Field(default=10, ge=1, le=60)


class Pagination(BaseModel):
    type: Literal["none", "page", "next_link"] = "none"
    page_param: str = Field(default="page", max_length=50)
    size_param: str = Field(default="page_size", max_length=50)
    page_size: int = Field(default=50, ge=1, le=1000)
    total_pages_path: str | None = Field(default="total_pages", max_length=100)
    total_path: str | None = Field(default=None, max_length=100)
    next_path: str | None = Field(default="next", max_length=100)


class RestEndpoint(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_\-]+$")
    path: str = Field(min_length=1, max_length=500)
    method: Literal["GET"] = "GET"
    records_path: str | None = Field(default=None, max_length=100)
    id_field: str | None = Field(default=None, max_length=100)
    pagination: Pagination = Pagination()

    @field_validator("path")
    @classmethod
    def _relative(cls, v: str) -> str:
        p = urlparse(v)
        if p.scheme or p.netloc or v.startswith("//"):
            raise ValueError("Use a path relative to the base URL, such as /api/invoices.")
        if ".." in v.split("/"):
            raise ValueError("The path cannot contain '..'.")
        return v


class RestSettings(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    auth_type: Literal["none", "api_key", "bearer"] = "none"
    api_key_header: str = Field(default="X-API-Key", max_length=100, pattern=r"^[A-Za-z0-9\-]+$")
    health_path: str | None = Field(default=None, max_length=500)
    timeout_seconds: float = Field(default=10, ge=1, le=60)
    endpoints: list[RestEndpoint] = Field(min_length=1, max_length=20)

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        p = urlparse(v)
        if p.scheme not in ("http", "https") or not p.netloc:
            raise ValueError("Enter a full http:// or https:// URL.")
        if p.username or p.password:
            raise ValueError("Put credentials in the authentication fields, not the URL.")
        return v.rstrip("/")

    @model_validator(mode="after")
    def _unique(self):
        names = [e.name for e in self.endpoints]
        if len(names) != len(set(names)):
            raise ValueError("Endpoint names must be unique.")
        return self


class Secrets(BaseModel):
    """Leave a value out (or null) to keep the stored one. Send an empty string to clear it."""

    password: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=2000)
    token: str | None = Field(default=None, max_length=4000)


class PostgresConfig(BaseModel):
    type: Literal["postgres"]
    settings: PostgresSettings
    secrets: Secrets = Secrets()


class MongoConfig(BaseModel):
    type: Literal["mongodb"]
    settings: MongoSettings
    secrets: Secrets = Secrets()


class RestConfig(BaseModel):
    type: Literal["rest_api"]
    settings: RestSettings
    secrets: Secrets = Secrets()


ConnectorConfigBody = Annotated[PostgresConfig | MongoConfig | RestConfig, Field(discriminator="type")]


class TestOut(BaseModel):
    ok: bool
    status: ConnectorStatus
    message: str
    latency_ms: int | None
    details: dict
    tested_at: datetime


class DiscoveredDataset(BaseModel):
    schema_id: uuid.UUID
    dataset: str
    kind: str
    version: int
    change: Literal["new", "new_version", "unchanged"]
    field_count: int
    record_count: int | None


class DiscoverOut(BaseModel):
    datasets: list[DiscoveredDataset]
    suggestions_created: int


class DatasetSyncResult(BaseModel):
    dataset: str
    fetched: int
    stored: int
    valid: int
    invalid: int
    normalized: int
    incomplete: int
    removed: int


class SyncOut(BaseModel):
    datasets: list[DatasetSyncResult]
    synced_at: datetime
    truncated: bool


class PreviewOut(BaseModel):
    dataset: str
    records: list[dict]
    fetched_at: datetime
