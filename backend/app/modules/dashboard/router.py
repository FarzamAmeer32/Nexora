from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user
from app.db.base import utcnow
from app.db.models import AuditEvent, ConnectorConfig, ConnectorStatus, Organization
from app.db.session import get_db
from app.modules.dashboard.schemas import (
    ActivityItem, AgentRunsSection, ConnectorHealth, DashboardSummary, Metric,
)

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def summary(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    connectors = db.scalars(
        select(ConnectorConfig).where(ConnectorConfig.organization_id == user.org_id).order_by(ConnectorConfig.created_at)
    ).all()
    connected = sum(1 for c in connectors if c.status == ConnectorStatus.connected)
    activity = db.scalars(
        select(AuditEvent).where(AuditEvent.organization_id == user.org_id).order_by(AuditEvent.created_at.desc()).limit(8)
    ).all()
    events_24h = db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.organization_id == user.org_id)) or 0

    metrics = [
        Metric(key="connected_sources", label="Connected sources", value=connected, origin="live",
               hint=f"of {len(connectors)} connectors"),
        Metric(key="validated_records", label="Validated records", value=None, origin="not_available",
               available_in="v0.2", hint="Schema validation arrives with the data connectors"),
        Metric(key="ontology_concepts", label="Ontology concepts", value=None, origin="not_available",
               available_in="v0.2", hint="Ontology Studio arrives in v0.2"),
        Metric(key="active_workflows", label="Active AI workflows", value=None, origin="not_available",
               available_in="v0.3", hint="The AI agent and workflow arrive in v0.3"),
        Metric(key="audit_events", label="Audit events recorded", value=events_24h, origin="live"),
    ]
    return DashboardSummary(
        organization_name=org.name if org else "",
        generated_at=utcnow(),
        metrics=metrics,
        connector_health=[ConnectorHealth(id=c.id, name=c.name, type=c.type, status=c.status, last_synced_at=c.last_synced_at) for c in connectors],
        recent_activity=[ActivityItem(id=a.id, actor_label=a.actor_label, action=a.action, status=a.status, created_at=a.created_at) for a in activity],
        recent_agent_runs=AgentRunsSection(available_in="v0.3", items=[]),
    )
