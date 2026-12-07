from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field


class WorkspaceSettings(BaseModel):
    timezone: str = "Asia/Karachi"
    currency: str = "PKR"
    date_format: str = "DD MMM YYYY"


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    workspace_code: str
    settings: WorkspaceSettings
    created_at: datetime
    member_count: int = 0


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    settings: WorkspaceSettings | None = None
