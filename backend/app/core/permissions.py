"""The permission matrix: one place that says what each role may do.

Every API route depends on `require_permission(...)` (or is listed in PUBLIC_ROUTES),
and a test walks the app's routes to prove it. Services ask `has_permission(...)`
instead of comparing roles, so changing what a role can do is a one-line edit here.
"""
from __future__ import annotations

import enum

from app.db.models import Role


class Permission(str, enum.Enum):
    dashboard_read = "dashboard:read"
    org_read = "org:read"
    org_manage = "org:manage"
    connectors_read = "connectors:read"
    connectors_manage = "connectors:manage"
    connectors_secrets_read = "connectors:secrets:read"  # which secret fields are set, never their values
    schemas_read = "schemas:read"
    schemas_manage = "schemas:manage"
    records_read = "records:read"
    ontology_read = "ontology:read"
    ontology_manage = "ontology:manage"
    mappings_read = "mappings:read"
    mappings_review = "mappings:review"
    entities_read = "entities:read"
    agent_use = "agent:use"
    agent_runs_read_all = "agent:runs:read_all"
    workflows_read = "workflows:read"
    workflows_run = "workflows:run"
    workflows_manage = "workflows:manage"
    tools_read = "tools:read"
    tools_govern = "tools:govern"
    audit_read = "audit:read"
    sessions_own = "sessions:own"


P = Permission

_MANAGER = frozenset({
    P.dashboard_read, P.org_read, P.connectors_read, P.schemas_read, P.ontology_read, P.mappings_read,
    P.entities_read, P.agent_use, P.workflows_read, P.workflows_run, P.tools_read, P.sessions_own,
})

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.admin: frozenset(Permission),
    Role.manager: _MANAGER,
}

DESCRIPTIONS: dict[Permission, str] = {
    P.dashboard_read: "See the dashboard",
    P.org_read: "See the organization",
    P.org_manage: "Change organization settings",
    P.connectors_read: "See connectors and their status",
    P.connectors_manage: "Configure, test, discover, sync and preview connectors",
    P.connectors_secrets_read: "See which credentials are set (never their values)",
    P.schemas_read: "See dataset schemas and validate a sample record",
    P.schemas_manage: "Edit validation rules",
    P.records_read: "Browse synced source records",
    P.ontology_read: "See the ontology",
    P.ontology_manage: "Edit concepts and relationships",
    P.mappings_read: "See field mappings",
    P.mappings_review: "Suggest, edit, approve and reject mappings",
    P.entities_read: "See normalized entities",
    P.agent_use: "Ask the AI agent and see own runs",
    P.agent_runs_read_all: "See every agent run in the organization",
    P.workflows_read: "See workflows and their runs",
    P.workflows_run: "Run workflows with one-off parameters",
    P.workflows_manage: "Change workflow defaults and switch workflows on or off",
    P.tools_read: "See the MCP tools",
    P.tools_govern: "Turn MCP tools on or off per role",
    P.audit_read: "Read the audit log",
    P.sessions_own: "See and sign out own sessions",
}


def permissions_for(role: Role) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in permissions_for(role)
