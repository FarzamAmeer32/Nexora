from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.core.errors import NotFoundError
from app.db.models import Organization, User
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.organizations.schemas import OrganizationOut, OrganizationUpdate, WorkspaceSettings

router = APIRouter(prefix="/org", tags=["organization"])


def _out(db: Session, org: Organization) -> OrganizationOut:
    members = db.scalar(select(func.count()).select_from(User).where(User.organization_id == org.id)) or 0
    return OrganizationOut(
        id=org.id, name=org.name, slug=org.slug, workspace_code=org.workspace_code,
        settings=WorkspaceSettings(**(org.settings or {})), created_at=org.created_at, member_count=members,
    )


@router.get("", response_model=OrganizationOut)
def get_org(user: CurrentUser = Depends(require_permission(P.org_read)), db: Session = Depends(get_db)):
    org = db.get(Organization, user.org_id)
    if org is None:
        raise NotFoundError("Organization not found.")
    return _out(db, org)


@router.patch("", response_model=OrganizationOut)
def update_org(
    body: OrganizationUpdate,
    user: CurrentUser = Depends(require_permission(P.org_manage)),
    db: Session = Depends(get_db),
):
    org = db.get(Organization, user.org_id)
    if org is None:
        raise NotFoundError("Organization not found.")
    changed: list[str] = []
    if body.name is not None and body.name != org.name:
        org.name = body.name
        changed.append("name")
    if body.settings is not None:
        org.settings = body.settings.model_dump()
        changed.append("settings")
    record_event(db, org_id=org.id, actor_user_id=user.id, actor_label=user.email, action="org.update",
                 target_type="organization", target_id=str(org.id), details={"fields": changed})
    db.refresh(org)
    return _out(db, org)
