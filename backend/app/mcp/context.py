"""The caller of an MCP tool. Every tool call runs inside exactly one context."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import uuid

from app.db.models import Role


@dataclass(frozen=True)
class ToolContext:
    org_id: uuid.UUID
    user_id: uuid.UUID | None
    role: Role
    actor_label: str
    run_id: uuid.UUID | None = None
    channel: str = "agent"  # agent | mcp_http


_current: ContextVar[ToolContext | None] = ContextVar("nexora_tool_context", default=None)


@contextmanager
def use_context(ctx: ToolContext) -> Iterator[ToolContext]:
    token = _current.set(ctx)
    try:
        yield ctx
    finally:
        _current.reset(token)


def current_context() -> ToolContext | None:
    return _current.get()
