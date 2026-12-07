from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_role
from app.db.models import AuditEvent, Role
from app.db.session import get_db
from app.modules.audit.schemas import AuditEventOut, AuditPage

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditPage)
def list_audit_events(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_role(Role.admin)),
    db: Session = Depends(get_db),
):
    base = select(AuditEvent).where(AuditEvent.organization_id == user.org_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)).all()
    return AuditPage(items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset)
