import csv
from datetime import datetime
import io
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.db.models import AuditEvent
from app.db.session import get_db
from app.modules.audit.schemas import AuditEventOut, AuditFacets, AuditPage
from app.modules.audit.service import record_event

router = APIRouter(prefix="/audit", tags=["audit"])

EXPORT_MAX = 10_000


class AuditFilters:
    def __init__(
        self,
        action: str | None = Query(None, max_length=80, description="Exact action, or a prefix ending in '.'"),
        status: str | None = Query(None, pattern="^(success|failure|denied|error)$"),
        actor: str | None = Query(None, max_length=320),
        run_id: str | None = Query(None, max_length=64),
        tool_name: str | None = Query(None, max_length=80),
        since: datetime | None = None,
        until: datetime | None = None,
    ):
        self.action, self.status, self.actor, self.run_id = action, status, actor, run_id
        self.tool_name, self.since, self.until = tool_name, since, until

    def apply(self, q: Select) -> Select:
        if self.action:
            q = q.where(AuditEvent.action.startswith(self.action) if self.action.endswith(".")
                        else AuditEvent.action == self.action)
        if self.status:
            q = q.where(AuditEvent.status == self.status)
        if self.actor:
            q = q.where(func.lower(AuditEvent.actor_label) == self.actor.lower())
        if self.run_id:
            q = q.where(AuditEvent.run_id == self.run_id)
        if self.tool_name:
            q = q.where(AuditEvent.tool_name == self.tool_name)
        if self.since:
            q = q.where(AuditEvent.created_at >= self.since)
        if self.until:
            q = q.where(AuditEvent.created_at <= self.until)
        return q


@router.get("", response_model=AuditPage)
def list_audit_events(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    filters: AuditFilters = Depends(),
    user: CurrentUser = Depends(require_permission(P.audit_read)),
    db: Session = Depends(get_db),
):
    base = filters.apply(select(AuditEvent).where(AuditEvent.organization_id == user.org_id))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)).all()
    return AuditPage(items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)


@router.get("/facets", response_model=AuditFacets)
def audit_facets(user: CurrentUser = Depends(require_permission(P.audit_read)), db: Session = Depends(get_db)):
    """The actions and people that appear in this organization's log, for the filter menus."""
    org = AuditEvent.organization_id == user.org_id
    actions = db.scalars(select(AuditEvent.action).where(org).distinct().order_by(AuditEvent.action)).all()
    actors = db.scalars(select(AuditEvent.actor_label).where(org).distinct().order_by(AuditEvent.actor_label)).all()
    return AuditFacets(actions=list(actions), actors=list(actors))


@router.get("/export.csv", response_class=StreamingResponse)
def export_audit(filters: AuditFilters = Depends(), user: CurrentUser = Depends(require_permission(P.audit_read)),
                 db: Session = Depends(get_db)):
    """Download the filtered log as CSV (newest first, at most 10,000 events). The export is itself audited."""
    rows = db.scalars(filters.apply(select(AuditEvent).where(AuditEvent.organization_id == user.org_id))
                      .order_by(AuditEvent.created_at.desc()).limit(EXPORT_MAX)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "user", "action", "status", "target_type", "target_id", "run_id", "tool", "duration_ms",
                "details"])
    for e in rows:
        w.writerow([e.created_at.isoformat(), _safe(e.actor_label), e.action, e.status, e.target_type or "",
                    e.target_id or "", e.run_id or "", e.tool_name or "", e.duration_ms if e.duration_ms is not None
                    else "", _safe(json.dumps(e.details, default=str, sort_keys=True))])
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="audit.export",
                 details={"rows": len(rows), "filters": {k: str(v) for k, v in vars(filters).items() if v}})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"content-disposition": 'attachment; filename="nexora-audit.csv"'})


def _safe(value: str) -> str:
    """Stop spreadsheet apps from treating a cell as a formula (CSV injection)."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
