import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_label: str
    action: str
    target_type: str | None
    target_id: str | None
    status: str
    run_id: str | None
    tool_name: str | None
    duration_ms: int | None
    details: dict
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int


class AuditFacets(BaseModel):
    actions: list[str]
    actors: list[str]
