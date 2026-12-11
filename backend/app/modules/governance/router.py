"""Tool governance: which roles may call each MCP tool, plus the read-only permission matrix."""
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.errors import NotFoundError
from app.core.permissions import DESCRIPTIONS, P, Permission, has_permission
from app.db.base import utcnow
from app.db.models import Role, ToolInvocation, ToolPolicy
from app.db.session import get_db
from app.mcp import gateway
from app.modules.audit.service import record_event
from app.modules.governance.schemas import PermissionRow, ToolGovernanceOut, ToolPolicyUpdate, ToolUsage

router = APIRouter(prefix="/governance", tags=["governance"])


def _tool_out(db: Session, org_id, spec: gateway.ToolSpec) -> ToolGovernanceOut:
    since = utcnow() - timedelta(days=7)
    rows = db.execute(select(ToolInvocation.status, func.count()).where(
        ToolInvocation.organization_id == org_id, ToolInvocation.tool_name == spec.name,
        ToolInvocation.created_at >= since).group_by(ToolInvocation.status)).all()
    counts = {status: n for status, n in rows}
    last = db.scalar(select(func.max(ToolInvocation.created_at)).where(
        ToolInvocation.organization_id == org_id, ToolInvocation.tool_name == spec.name))
    roles = gateway.permitted_roles(db, org_id, spec)
    return ToolGovernanceOut(
        name=spec.name, title=spec.title, description=spec.description, concept=spec.concept,
        source_hint=spec.source_hint, read_only=spec.read_only,
        default_roles=sorted(r.value for r in spec.allowed_roles),
        roles={r.value: r in roles for r in Role},
        usage=ToolUsage(calls_7d=sum(counts.values()), denied_7d=counts.get("denied", 0),
                        errors_7d=counts.get("error", 0), last_called_at=last),
    )


@router.get("/tools", response_model=list[ToolGovernanceOut])
def list_tool_policies(user: CurrentUser = Depends(require_permission(P.tools_govern)), db: Session = Depends(get_db)):
    return [_tool_out(db, user.org_id, spec) for spec in gateway.TOOLS.values()]


@router.put("/tools/{tool_name}/roles/{role}", response_model=ToolGovernanceOut)
def set_tool_policy(tool_name: str, role: Role, body: ToolPolicyUpdate,
                    user: CurrentUser = Depends(require_permission(P.tools_govern)), db: Session = Depends(get_db)):
    spec = gateway.TOOLS.get(tool_name)
    if spec is None:
        raise NotFoundError("Tool not found.")
    before = role in gateway.permitted_roles(db, user.org_id, spec)
    row = db.scalar(select(ToolPolicy).where(ToolPolicy.organization_id == user.org_id,
                                             ToolPolicy.tool_name == tool_name, ToolPolicy.role == role))
    if row is None:
        row = ToolPolicy(organization_id=user.org_id, tool_name=tool_name, role=role)
        db.add(row)
    row.enabled = body.enabled
    row.updated_by = user.id
    db.flush()
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="tool.policy_update",
                 target_type="tool", target_id=tool_name, tool_name=tool_name,
                 details={"role": role.value, "enabled": body.enabled, "was_enabled": before})
    return _tool_out(db, user.org_id, spec)


@router.get("/permissions", response_model=list[PermissionRow])
def permission_matrix(user: CurrentUser = Depends(require_permission(P.tools_govern))):
    return [PermissionRow(permission=p.value, description=DESCRIPTIONS[p],
                          roles={r.value: has_permission(r, p) for r in Role}) for p in Permission]
