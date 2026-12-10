from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel

from app.db.models import ConnectorStatus, ConnectorType

MetricOrigin = Literal["live", "demo_seed", "not_available"]


class Metric(BaseModel):
    key: str
    label: str
    value: int | None
    origin: MetricOrigin
    hint: str | None = None
    available_in: str | None = None


class ConnectorHealth(BaseModel):
    id: uuid.UUID
    name: str
    type: ConnectorType
    status: ConnectorStatus
    last_synced_at: datetime | None


class ActivityItem(BaseModel):
    id: uuid.UUID
    actor_label: str
    action: str
    status: str
    created_at: datetime


class AgentRunItem(BaseModel):
    id: uuid.UUID
    question: str
    status: str
    trigger: str
    actor_label: str
    started_at: datetime
    duration_ms: int | None
    matched: int | None


class AgentRunsSection(BaseModel):
    available_in: str | None
    items: list[AgentRunItem]


class DataOverview(BaseModel):
    connected_sources: int
    failed_sources: int
    datasets: int
    valid_records: int
    invalid_records: int
    approved_mappings: int
    pending_mappings: int
    last_synced_at: datetime | None


class DashboardSummary(BaseModel):
    organization_name: str
    generated_at: datetime
    metrics: list[Metric]
    connector_health: list[ConnectorHealth]
    recent_activity: list[ActivityItem]
    recent_agent_runs: AgentRunsSection
    data_overview: DataOverview
