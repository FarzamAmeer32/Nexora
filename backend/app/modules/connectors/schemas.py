from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict

from app.db.models import ConnectorStatus, ConnectorType


class ConnectorAction(BaseModel):
    key: str
    label: str
    enabled: bool
    reason: str | None = None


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
    actions: list[ConnectorAction] = []


class ConnectorStatusOut(BaseModel):
    id: uuid.UUID
    status: ConnectorStatus
    status_message: str | None
    last_tested_at: datetime | None
    last_synced_at: datetime | None
    healthy: bool
