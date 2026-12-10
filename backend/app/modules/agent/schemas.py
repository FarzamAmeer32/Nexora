from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    conversation_id: uuid.UUID | None = None

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Question is empty.")
        return v


class ToolInvocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tool_name: str
    channel: str
    status: str
    arguments: dict
    record_count: int
    sources: list[dict]
    error_code: str | None
    error_message: str | None
    duration_ms: int
    created_at: datetime


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID | None
    workflow_id: uuid.UUID | None
    trigger: str
    question: str
    status: str
    actor_label: str
    answer: str | None
    llm_provider: str
    llm_model: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    matched: int | None = None
    tool_count: int = 0


class RunOut(RunSummary):
    intent: dict[str, Any]
    steps: list[dict]
    answer_source: str | None
    result: dict[str, Any]
    sources: list[dict]
    warnings: list[str]
    error: str | None
    tool_invocations: list[ToolInvocationOut] = []


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    run_count: int = 0


class ConversationDetail(ConversationOut):
    runs: list[RunOut]


class ChatResponse(BaseModel):
    conversation: ConversationOut
    run: RunOut


class LLMSettingsOut(BaseModel):
    provider: str
    model: str
    base_url: str | None
    temperature: float
    max_tokens: int
    api_key_configured: bool
    ready: bool


class AgentSettingsOut(BaseModel):
    llm: LLMSettingsOut
    max_tool_calls_per_run: int
    max_records_per_tool_call: int
    unpaid_invoice_statuses: list[str]
    graph: list[dict]
    mcp_http_enabled: bool
    mcp_http_path: str


class ToolOut(BaseModel):
    name: str
    title: str
    description: str
    concept: str
    source_hint: str
    read_only: bool
    allowed_roles: list[str]
    permitted: bool
    input_schema: dict
    max_limit: int
