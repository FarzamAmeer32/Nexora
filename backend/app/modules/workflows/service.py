"""Reusable workflows: saved, parameterised agent analyses."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.analysis import money
from app.agent.plan import AgentPlan
from app.core.errors import NotFoundError
from app.db.models import AgentRun, Workflow

HIGH_VALUE_UNPAID = {
    "key": "high_value_unpaid",
    "name": "High-value customers with unpaid invoices",
    "description": ("Finds customers whose total purchases (order store) pass a threshold and who still owe "
                    "money on at least one invoice (invoice service). Joins all three sources on the approved "
                    "customer ID mappings and lists the supporting records."),
    "intent": "customer_screen",
    "parameters": {"purchase_threshold": 100000, "currency": "PKR", "comparison": "gt", "require_unpaid": True},
}

DEFAULT_WORKFLOWS = [HIGH_VALUE_UNPAID]


def ensure_default_workflows(db: Session, org_id: uuid.UUID) -> list[str]:
    created = []
    for spec in DEFAULT_WORKFLOWS:
        exists = db.scalar(select(Workflow.id).where(Workflow.organization_id == org_id, Workflow.key == spec["key"]))
        if exists is None:
            db.add(Workflow(organization_id=org_id, **spec))
            created.append(f"workflow:{spec['key']}")
    db.flush()
    return created


def get_workflow(db: Session, org_id: uuid.UUID, key: str) -> Workflow:
    wf = db.scalar(select(Workflow).where(Workflow.organization_id == org_id, Workflow.key == key))
    if wf is None:
        raise NotFoundError("Workflow not found.")
    return wf


def plan_for(wf: Workflow, overrides: dict) -> tuple[AgentPlan, str]:
    params = {**wf.parameters, **{k: v for k, v in overrides.items() if v is not None}}
    threshold, currency = params.get("purchase_threshold"), params.get("currency") or "PKR"
    concepts = ["Customer"] + (["Order"] if threshold is not None else []) + \
               (["Invoice"] if params.get("require_unpaid") else [])
    plan = AgentPlan(intent=wf.intent, concepts=concepts, purchase_threshold=threshold,
                     comparison=params.get("comparison", "gt"), currency=currency,
                     require_unpaid=bool(params.get("require_unpaid")),
                     reasoning=f"Workflow '{wf.name}' with its saved parameters.")
    parts = []
    if threshold is not None:
        parts.append(f"have purchased {'more than' if plan.comparison == 'gt' else 'at least'} {money(threshold, currency)}")
    if plan.require_unpaid:
        parts.append("have unpaid invoices")
    question = "Show me customers who " + " and ".join(parts) + "." if parts else "Show me all customers."
    return plan, question


def stats(db: Session, wf: Workflow) -> dict:
    count = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.workflow_id == wf.id)) or 0
    last = db.scalar(select(AgentRun).where(AgentRun.workflow_id == wf.id).order_by(AgentRun.started_at.desc()).limit(1))
    return {"run_count": count, "last_run_at": last.started_at if last else None,
            "last_run_status": last.status.value if last else None, "last_run_id": last.id if last else None}
