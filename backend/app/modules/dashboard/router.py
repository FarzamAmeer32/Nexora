from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.db.base import utcnow
from app.db.models import (
    AgentRun, AuditEvent, ConnectorConfig, ConnectorStatus, MappingStatus, OntologyConcept, Organization, SemanticMapping,
    SourceRecord, SourceSchema, ValidationStatus, Workflow,
)
from app.modules.agent.service import summary as run_summary, visible_runs
from app.db.session import get_db
from app.modules.dashboard.schemas import (
    ActivityItem, AgentRunItem, AgentRunsSection, ConnectorHealth, DashboardSummary, DataOverview, Metric,
)


def _count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def summary(user: CurrentUser = Depends(require_permission(P.dashboard_read)), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    connectors = db.scalars(
        select(ConnectorConfig).where(ConnectorConfig.organization_id == user.org_id).order_by(ConnectorConfig.created_at)
    ).all()
    connected = sum(1 for c in connectors if c.status == ConnectorStatus.connected)
    failed = sum(1 for c in connectors if c.status == ConnectorStatus.failed)
    org_id = user.org_id
    valid = _count(db, SourceRecord, SourceRecord.organization_id == org_id,
                   SourceRecord.validation_status == ValidationStatus.valid)
    invalid = _count(db, SourceRecord, SourceRecord.organization_id == org_id,
                     SourceRecord.validation_status == ValidationStatus.invalid)
    concepts = _count(db, OntologyConcept, OntologyConcept.organization_id == org_id)
    approved = _count(db, SemanticMapping, SemanticMapping.organization_id == org_id,
                      SemanticMapping.status == MappingStatus.approved)
    pending = _count(db, SemanticMapping, SemanticMapping.organization_id == org_id,
                     SemanticMapping.status == MappingStatus.suggested)
    datasets = _count(db, SourceSchema, SourceSchema.organization_id == org_id, SourceSchema.is_active.is_(True))
    synced = [c.last_synced_at for c in connectors if c.last_synced_at]
    activity = db.scalars(
        select(AuditEvent).where(AuditEvent.organization_id == user.org_id).order_by(AuditEvent.created_at.desc()).limit(8)
    ).all()
    active_workflows = _count(db, Workflow, Workflow.organization_id == org_id, Workflow.is_active.is_(True))
    run_total = _count(db, AgentRun, AgentRun.organization_id == org_id)
    recent_runs = db.scalars(visible_runs(user).order_by(AgentRun.started_at.desc()).limit(5)).all()
    events_24h = db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.organization_id == user.org_id)) or 0

    metrics = [
        Metric(key="connected_sources", label="Connected sources", value=connected, origin="live",
               hint=f"of {len(connectors)} connectors"),
        Metric(key="validated_records", label="Validated records", value=valid, origin="live",
               hint=f"{invalid} failed validation" if invalid else "No validation failures"),
        Metric(key="ontology_concepts", label="Ontology concepts", value=concepts, origin="live",
               hint=f"{pending} mappings to review" if pending else f"{approved} mappings approved"),
        Metric(key="active_workflows", label="Active AI workflows", value=active_workflows, origin="live",
               hint=f"{run_total} agent run{'s' if run_total != 1 else ''} so far"),
        Metric(key="audit_events", label="Audit events recorded", value=events_24h, origin="live"),
    ]
    return DashboardSummary(
        organization_name=org.name if org else "",
        generated_at=utcnow(),
        metrics=metrics,
        connector_health=[ConnectorHealth(id=c.id, name=c.name, type=c.type, status=c.status, last_synced_at=c.last_synced_at) for c in connectors],
        recent_activity=[ActivityItem(id=a.id, actor_label=a.actor_label, action=a.action, status=a.status, created_at=a.created_at) for a in activity],
        recent_agent_runs=AgentRunsSection(available_in=None, items=[
            AgentRunItem(**run_summary(r).model_dump(include={"id", "question", "status", "trigger", "actor_label",
                                                               "started_at", "duration_ms", "matched"}))
            for r in recent_runs]),
        data_overview=DataOverview(
            connected_sources=connected, failed_sources=failed, datasets=datasets, valid_records=valid,
            invalid_records=invalid, approved_mappings=approved, pending_mappings=pending,
            last_synced_at=max(synced) if synced else None,
        ),
    )
