from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ToolUsage(BaseModel):
    calls_7d: int
    denied_7d: int
    errors_7d: int
    last_called_at: datetime | None


class ToolGovernanceOut(BaseModel):
    name: str
    title: str
    description: str
    concept: str
    source_hint: str
    read_only: bool
    default_roles: list[str]
    roles: dict[str, bool]
    usage: ToolUsage


class ToolPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class PermissionRow(BaseModel):
    permission: str
    description: str
    roles: dict[str, bool]
