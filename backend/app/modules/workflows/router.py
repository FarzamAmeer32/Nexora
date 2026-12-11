from datetime import datetime
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.runner import run_agent
from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.core.errors import ConflictError
from app.db.models import AgentRun, Workflow
from app.db.session import get_db
from app.modules.agent import service as agent_service
from app.modules.agent.schemas import RunOut, RunSummary
from app.modules.audit.service import record_event
from app.modules.workflows import service

router = APIRouter(prefix="/workflows", tags=["workflows"])


class WorkflowParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_threshold: float | None = Field(default=None, ge=0, le=1e12)
    comparison: Literal["gt", "gte"] | None = None
    require_unpaid: bool | None = None


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    name: str
    description: str
    intent: str
    parameters: dict
    is_active: bool
    updated_at: datetime
    run_count: int = 0
    last_run_at: datetime | None = None
    last_run_status: str | None = None
    last_run_id: uuid.UUID | None = None
    tools: list[str] = ["lookup_customers", "lookup_orders", "lookup_invoices"]


class WorkflowUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameters: WorkflowParameters | None = None
    is_active: bool | None = None


def _out(db: Session, wf: Workflow) -> WorkflowOut:
    return WorkflowOut.model_validate(wf).model_copy(update=service.stats(db, wf))


@router.get("", response_model=list[WorkflowOut])
def list_workflows(user: CurrentUser = Depends(require_permission(P.workflows_read)), db: Session = Depends(get_db)):
    wfs = db.scalars(select(Workflow).where(Workflow.organization_id == user.org_id).order_by(Workflow.name)).all()
    return [_out(db, w) for w in wfs]


@router.get("/{key}", response_model=WorkflowOut)
def get_workflow(key: str, user: CurrentUser = Depends(require_permission(P.workflows_read)), db: Session = Depends(get_db)):
    return _out(db, service.get_workflow(db, user.org_id, key))


@router.patch("/{key}", response_model=WorkflowOut)
def update_workflow(key: str, body: WorkflowUpdate, user: CurrentUser = Depends(require_permission(P.workflows_manage)),
                    db: Session = Depends(get_db)):
    wf = service.get_workflow(db, user.org_id, key)
    changes = {}
    if body.parameters is not None:
        updates = body.parameters.model_dump(exclude_none=True)
        wf.parameters = {**wf.parameters, **updates}
        changes["parameters"] = updates
    if body.is_active is not None:
        wf.is_active = body.is_active
        changes["is_active"] = body.is_active
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="workflow.update",
                 target_type="workflow", target_id=str(wf.id), details={"key": key, **changes}, commit=False)
    db.commit()
    return _out(db, wf)


@router.post("/{key}/run", response_model=RunOut)
def run_workflow(key: str, body: WorkflowParameters | None = None, user: CurrentUser = Depends(require_permission(P.workflows_run)),
                 db: Session = Depends(get_db)):
    """Run the workflow with its saved parameters, or with one-off overrides."""
    wf = service.get_workflow(db, user.org_id, key)
    if not wf.is_active:
        raise ConflictError("This workflow is turned off. An administrator can turn it on in Workflows.")
    plan, question = service.plan_for(wf, (body.model_dump() if body else {}))
    run = run_agent(db, user, question, workflow=wf, preset_plan=plan.model_dump(), trigger="workflow")
    return agent_service.detail(db, run)


@router.get("/{key}/runs", response_model=list[RunSummary])
def workflow_runs(key: str, limit: int = Query(20, ge=1, le=100), user: CurrentUser = Depends(require_permission(P.workflows_read)),
                  db: Session = Depends(get_db)):
    wf = service.get_workflow(db, user.org_id, key)
    rows = db.scalars(agent_service.visible_runs(user).where(AgentRun.workflow_id == wf.id)
                      .order_by(AgentRun.started_at.desc()).limit(limit)).all()
    return [agent_service.summary(r) for r in rows]
