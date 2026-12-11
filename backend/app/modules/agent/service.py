"""Conversations and agent run lookups (organization- and user-scoped)."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser
from app.core.errors import NotFoundError
from app.core.permissions import P
from app.db.models import AgentRun, Conversation, ToolInvocation
from app.modules.agent.schemas import ConversationOut, RunOut, RunSummary, ToolInvocationOut


def _matched(run: AgentRun) -> int | None:
    data = (run.result or {}).get("data") or {}
    return len(data.get("rows", [])) if data.get("kind") == "customer_screen" else None


def summary(run: AgentRun) -> RunSummary:
    out = RunSummary.model_validate(run)
    out.matched = _matched(run)
    out.tool_count = len((run.result or {}).get("tool_calls", []))
    return out


def detail(db: Session, run: AgentRun) -> RunOut:
    out = RunOut.model_validate(run, from_attributes=True)
    out.matched = _matched(run)
    out.tool_count = len((run.result or {}).get("tool_calls", []))
    invs = db.scalars(select(ToolInvocation).where(ToolInvocation.run_id == run.id)
                      .order_by(ToolInvocation.created_at)).all()
    out.tool_invocations = [ToolInvocationOut.model_validate(i) for i in invs]
    return out


def visible_runs(user: CurrentUser):
    """Admins see every run in the organization; other roles see their own."""
    q = select(AgentRun).where(AgentRun.organization_id == user.org_id)
    if not user.can(P.agent_runs_read_all):
        q = q.where(AgentRun.user_id == user.id)
    return q


def get_run(db: Session, user: CurrentUser, run_id: uuid.UUID) -> AgentRun:
    run = db.scalar(visible_runs(user).where(AgentRun.id == run_id))
    if run is None:
        raise NotFoundError("Agent run not found.")
    return run


def get_conversation(db: Session, user: CurrentUser, conversation_id: uuid.UUID) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.id == conversation_id,
                                                Conversation.organization_id == user.org_id,
                                                Conversation.user_id == user.id))
    if conv is None:
        raise NotFoundError("Conversation not found.")
    return conv


def conversation_out(db: Session, conv: Conversation) -> ConversationOut:
    out = ConversationOut.model_validate(conv)
    out.run_count = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.conversation_id == conv.id)) or 0
    return out


def new_conversation(db: Session, user: CurrentUser, question: str) -> Conversation:
    title = question if len(question) <= 80 else question[:77].rstrip() + "..."
    conv = Conversation(organization_id=user.org_id, user_id=user.id, title=title)
    db.add(conv)
    db.flush()
    return conv
