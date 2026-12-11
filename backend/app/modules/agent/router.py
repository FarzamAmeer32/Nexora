import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import llm
from app.agent.graph import GRAPH_NODES
from app.agent.runner import run_agent
from app.core.config import get_settings
from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.db.models import AgentRun, Conversation
from app.db.session import get_db
from app.mcp import gateway
from app.modules.agent import service
from app.modules.agent.schemas import (
    AgentSettingsOut, ChatRequest, ChatResponse, ConversationDetail, ConversationOut, RunOut, RunSummary, ToolOut,
)

router = APIRouter(tags=["agent"])


@router.post("/agent/chat", response_model=ChatResponse)
def chat(body: ChatRequest, user: CurrentUser = Depends(require_permission(P.agent_use)), db: Session = Depends(get_db)):
    """Ask the agent a question. Creates a conversation when none is given."""
    if body.conversation_id:
        conv = service.get_conversation(db, user, body.conversation_id)
    else:
        conv = service.new_conversation(db, user, body.question)
        db.commit()
    run = run_agent(db, user, body.question, conversation=conv)
    return ChatResponse(conversation=service.conversation_out(db, conv), run=service.detail(db, run))


@router.get("/agent/conversations", response_model=list[ConversationOut])
def conversations(user: CurrentUser = Depends(require_permission(P.agent_use)), db: Session = Depends(get_db)):
    convs = db.scalars(select(Conversation).where(Conversation.organization_id == user.org_id,
                                                  Conversation.user_id == user.id)
                       .order_by(Conversation.updated_at.desc()).limit(50)).all()
    return [service.conversation_out(db, c) for c in convs]


@router.get("/agent/conversations/{conversation_id}", response_model=ConversationDetail)
def conversation(conversation_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.agent_use)),
                 db: Session = Depends(get_db)):
    conv = service.get_conversation(db, user, conversation_id)
    runs = db.scalars(select(AgentRun).where(AgentRun.conversation_id == conv.id).order_by(AgentRun.started_at)).all()
    out = service.conversation_out(db, conv)
    return ConversationDetail(**out.model_dump(), runs=[service.detail(db, r) for r in runs])


@router.get("/agent/runs", response_model=list[RunSummary])
def runs(limit: int = Query(20, ge=1, le=100), user: CurrentUser = Depends(require_permission(P.agent_use)),
         db: Session = Depends(get_db)):
    rows = db.scalars(service.visible_runs(user).order_by(AgentRun.started_at.desc()).limit(limit)).all()
    return [service.summary(r) for r in rows]


@router.get("/agent/runs/{run_id}", response_model=RunOut)
def run(run_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.agent_use)), db: Session = Depends(get_db)):
    return service.detail(db, service.get_run(db, user, run_id))


@router.get("/agent/settings", response_model=AgentSettingsOut)
def agent_settings(user: CurrentUser = Depends(require_permission(P.agent_use))):
    s = get_settings()
    return AgentSettingsOut(llm=llm.describe(s), max_tool_calls_per_run=s.agent_max_tool_calls,
                            max_records_per_tool_call=s.mcp_tool_max_limit,
                            unpaid_invoice_statuses=sorted(s.unpaid_status_set), graph=GRAPH_NODES,
                            mcp_http_enabled=s.mcp_http_enabled, mcp_http_path="/mcp")


@router.get("/mcp/tools", response_model=list[ToolOut])
def mcp_tools(user: CurrentUser = Depends(require_permission(P.tools_read))):
    """The tools registered with the MCP gateway, and whether the caller may use each one."""
    return gateway.describe_tools(user.role, user.org_id)
