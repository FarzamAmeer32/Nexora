"""v1.0 hardening: sessions and refresh tokens, lockout, the permission matrix,
tool governance, the outbound connection policy, key rotation, audit filters and
production settings."""
import csv
import io

from fastapi.routing import APIRoute
import pytest
from sqlalchemy import select

from app.core import config
from app.core.crypto import decrypt_secrets, encrypt_secrets
from app.core.permissions import P, ROLE_PERMISSIONS, Permission
from app.db.models import AuditEvent, ConnectorConfig, Role
from app.db.session import get_sessionmaker
from app.main import app
from app.mcp import gateway
from app.mcp.context import ToolContext
from tests.conftest import ADMIN, CONFIGS, MANAGER, connectors_by_type, login
from tests.test_agent import agent_sources, ask, ready  # noqa: F401  (fixtures)

COOKIE = "nexora_refresh"


def _login_full(client, creds):
    r = client.post("/api/v1/auth/login", json={"email": creds[0], "password": creds[1]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r


def _settings():
    return config.get_settings()


# -- Sessions and refresh tokens -------------------------------------------------------

def test_login_sets_httponly_refresh_cookie(client):
    _, r = _login_full(client, ADMIN)
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v1/auth" in cookie
    assert r.json()["expires_in"] == 15 * 60


def test_refresh_rotates_token_and_old_one_cannot_be_reused(client):
    headers, _ = _login_full(client, ADMIN)
    first = client.cookies.get(COOKIE)
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200
    second = client.cookies.get(COOKIE)
    assert second and second != first
    new_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/v1/org", headers=new_headers).status_code == 200

    # Replaying the rotated-out token means it was copied: the whole session ends.
    client.cookies.set(COOKIE, first, path="/api/v1/auth")
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_ended"
    assert client.get("/api/v1/org", headers=new_headers).status_code == 401
    assert client.get("/api/v1/org", headers=headers).status_code == 401
    db = get_sessionmaker()()
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.session_revoked")).all()
    assert ev and ev[0].details["reason"] == "refresh_token_reuse"
    db.close()


def test_refresh_without_cookie_or_after_logout_fails(client):
    client.cookies.clear()
    assert client.post("/api/v1/auth/refresh").status_code == 401
    headers, _ = _login_full(client, MANAGER)
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_sessions_list_and_revoke_other_session(client):
    phone, _ = _login_full(client, ADMIN)
    laptop, _ = _login_full(client, ADMIN)
    sessions = client.get("/api/v1/auth/sessions", headers=laptop).json()
    assert len(sessions) == 2
    assert sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])
    assert client.post(f"/api/v1/auth/sessions/{other['id']}/revoke", headers=laptop).status_code == 204
    assert client.get("/api/v1/org", headers=phone).status_code == 401
    assert client.get("/api/v1/org", headers=laptop).status_code == 200


def test_revoke_others_keeps_current_session(client):
    a, _ = _login_full(client, MANAGER)
    b, _ = _login_full(client, MANAGER)
    c, _ = _login_full(client, MANAGER)
    assert client.post("/api/v1/auth/sessions/revoke-others", headers=c).status_code == 204
    assert client.get("/api/v1/org", headers=a).status_code == 401
    assert client.get("/api/v1/org", headers=b).status_code == 401
    assert client.get("/api/v1/org", headers=c).status_code == 200


def test_cannot_revoke_someone_elses_session(client):
    admin, _ = _login_full(client, ADMIN)
    manager, _ = _login_full(client, MANAGER)
    mine = client.get("/api/v1/auth/sessions", headers=manager).json()[0]["id"]
    assert client.post(f"/api/v1/auth/sessions/{mine}/revoke", headers=admin).status_code == 404
    assert client.get("/api/v1/org", headers=manager).status_code == 200


def test_token_without_session_is_rejected(client):
    import uuid

    from app.core.security import create_access_token

    db = get_sessionmaker()()
    from app.db.models import User
    user = db.scalar(select(User).where(User.email == ADMIN[0]))
    db.close()
    token, _ = create_access_token(user_id=user.id, org_id=user.organization_id, role="admin")
    assert client.get("/api/v1/org", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    token, _ = create_access_token(user_id=user.id, org_id=user.organization_id, role="admin", session_id=uuid.uuid4())
    r = client.get("/api/v1/org", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"


def test_lockout_after_repeated_failures(client):
    for _ in range(5):
        r = client.post("/api/v1/auth/login", json={"email": MANAGER[0], "password": "wrong"})
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    r = client.post("/api/v1/auth/login", json={"email": MANAGER[0], "password": MANAGER[1]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "account_locked"
    # Other accounts are unaffected.
    login(client, ADMIN)


def test_lockout_lifts_after_the_wait(client):
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": MANAGER[0], "password": "wrong"})
    db = get_sessionmaker()()
    from app.db.models import User
    u = db.scalar(select(User).where(User.email == MANAGER[0]))
    u.locked_until = None
    db.commit()
    db.close()
    login(client, MANAGER)


def test_me_lists_permissions(client, admin_headers, manager_headers):
    admin = client.get("/api/v1/auth/me", headers=admin_headers).json()["permissions"]
    manager = client.get("/api/v1/auth/me", headers=manager_headers).json()["permissions"]
    assert set(admin) == {p.value for p in Permission}
    assert "agent:use" in manager and "audit:read" not in manager and "connectors:manage" not in manager


# -- Permission matrix -------------------------------------------------------------------

PUBLIC = {("POST", "/api/v1/auth/login"), ("POST", "/api/v1/auth/refresh"), ("GET", "/api/v1/health"),
          ("GET", "/api/v1/health/ready")}
SIGNED_IN_ONLY = {("POST", "/api/v1/auth/logout"), ("GET", "/api/v1/auth/me")}


def _permission_of(route):
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        perm = getattr(dep.call, "__permission__", None)
        if perm is not None:
            return perm
        stack.extend(dep.dependencies)
    return None


class _R:
    def __init__(self, path, route):
        self.path, self.dependant = path, route.dependant


def _walk(routes, prefix=""):
    # FastAPI 0.16x wraps included routers; walk them to reach every APIRoute with its full path.
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            yield from _walk(r.original_router.routes, prefix + r.include_context.prefix)


def _api_routes():
    found = [(path, r) for path, r in _walk(app.routes) if path.startswith("/api/v1")]
    assert len(found) >= 50
    for path, r in found:
        for m in r.methods:
            yield m, _R(path, r)


def test_every_endpoint_declares_a_permission():
    missing = [(m, r.path) for m, r in _api_routes()
               if (m, r.path) not in PUBLIC | SIGNED_IN_ONLY and _permission_of(r) is None]
    assert missing == []


def test_public_endpoints_are_only_login_refresh_and_health(client):
    for m, r in _api_routes():
        if (m, r.path) in PUBLIC or "{" in r.path:
            continue
        res = client.request(m, r.path, json={})
        assert res.status_code == 401, (m, r.path, res.status_code)


def test_manager_is_refused_every_admin_only_endpoint(client, manager_headers):
    manager = ROLE_PERMISSIONS[Role.manager]
    checked = 0
    for m, r in _api_routes():
        perm = _permission_of(r)
        if perm is None or perm in manager:
            continue
        path = r.path.replace("{connector_id}", "00000000-0000-0000-0000-000000000001")
        for name in ("schema_id", "mapping_id", "concept_id", "rel_id", "key", "tool_name", "role", "dataset",
                     "session_id"):
            path = path.replace("{" + name + "}", "manager" if name == "role" else "x")
        res = client.request(m, path, json={}, headers=manager_headers)
        assert res.status_code in (403, 422), (m, r.path, res.status_code)
        if res.status_code == 403:
            checked += 1
    assert checked >= 20


# -- Tool governance -----------------------------------------------------------------------

def test_governance_requires_admin(client, manager_headers, admin_headers):
    assert client.get("/api/v1/governance/tools", headers=manager_headers).status_code == 403
    tools = client.get("/api/v1/governance/tools", headers=admin_headers).json()
    assert [t["name"] for t in tools] == ["lookup_customers", "lookup_orders", "lookup_invoices"]
    assert all(t["roles"] == {"admin": True, "manager": True} and t["read_only"] for t in tools)
    matrix = client.get("/api/v1/governance/permissions", headers=admin_headers).json()
    row = next(r for r in matrix if r["permission"] == "audit:read")
    assert row["roles"] == {"admin": True, "manager": False}


def test_turning_a_tool_off_for_managers_blocks_the_agent(client, admin_headers, manager_headers, ready):
    r = client.put("/api/v1/governance/tools/lookup_invoices/roles/manager", json={"enabled": False},
                   headers=admin_headers)
    assert r.status_code == 200 and r.json()["roles"] == {"admin": True, "manager": False}

    run = ask(client, manager_headers)["run"]
    assert run["status"] == "failed"
    assert "lookup_invoices" in run["answer"]
    tools = {t["name"]: t for t in client.get("/api/v1/mcp/tools", headers=manager_headers).json()}
    assert tools["lookup_invoices"]["permitted"] is False and tools["lookup_customers"]["permitted"] is True

    # Admins are unaffected, and the change is audited.
    assert ask(client, admin_headers)["run"]["status"] in ("succeeded", "partial")
    ev = client.get("/api/v1/audit?action=tool.policy_update", headers=admin_headers).json()["items"]
    assert ev[0]["details"] == {"role": "manager", "enabled": False, "was_enabled": True}

    client.put("/api/v1/governance/tools/lookup_invoices/roles/manager", json={"enabled": True}, headers=admin_headers)
    assert ask(client, manager_headers)["run"]["status"] in ("succeeded", "partial")


def test_gateway_denies_a_disabled_tool_and_records_it(client, admin_headers):
    client.put("/api/v1/governance/tools/lookup_customers/roles/manager", json={"enabled": False},
               headers=admin_headers)
    db = get_sessionmaker()()
    from app.db.models import User
    m = db.scalar(select(User).where(User.email == MANAGER[0]))
    db.close()
    ctx = ToolContext(org_id=m.organization_id, user_id=m.id, role=Role.manager, actor_label=m.email)
    env = gateway.call_tool("lookup_customers", {"customer_id": "C-1001"}, ctx)
    assert env["ok"] is False and env["error"]["code"] == "forbidden"
    assert "Tool governance" in env["error"]["message"]
    usage = {t["name"]: t["usage"] for t in client.get("/api/v1/governance/tools", headers=admin_headers).json()}
    assert usage["lookup_customers"]["denied_7d"] == 1


def test_tool_policy_is_per_organization(client, admin_headers, other_headers):
    client.put("/api/v1/governance/tools/lookup_orders/roles/manager", json={"enabled": False}, headers=admin_headers)
    other = {t["name"]: t for t in client.get("/api/v1/governance/tools", headers=other_headers).json()}
    assert other["lookup_orders"]["roles"]["manager"] is True


def test_governance_rejects_unknown_tool_and_extra_fields(client, admin_headers):
    assert client.put("/api/v1/governance/tools/drop_tables/roles/manager", json={"enabled": True},
                      headers=admin_headers).status_code == 404
    assert client.put("/api/v1/governance/tools/lookup_orders/roles/manager", json={"enabled": True, "x": 1},
                      headers=admin_headers).status_code == 422


# -- Outbound connection policy ---------------------------------------------------------------

@pytest.fixture
def policy(monkeypatch):
    def set_(allowed: str = "", tls: bool | None = False):
        monkeypatch.setattr(_settings(), "connector_allowed_hosts", allowed)
        monkeypatch.setattr(_settings(), "connector_require_tls", tls)
    return set_


def _configure(client, headers, ctype, **settings):
    c = connectors_by_type(client, headers)[ctype]
    body = {**CONFIGS[ctype], "settings": {**CONFIGS[ctype]["settings"], **settings}}
    return client.put(f"/api/v1/connectors/{c['id']}/config", json=body, headers=headers), c


def test_allowed_hosts_block_unlisted_host(client, admin_headers, policy):
    policy("orders-db,*.corp.example,10.0.0.0/8")
    r, _ = _configure(client, admin_headers, "postgres", host="customers-db")
    assert r.status_code == 422 and r.json()["error"]["code"] == "connector_policy"
    assert "CONNECTOR_ALLOWED_HOSTS" in r.json()["error"]["message"]
    assert _configure(client, admin_headers, "postgres", host="pg.corp.example")[0].status_code == 200
    assert _configure(client, admin_headers, "postgres", host="10.1.2.3")[0].status_code == 200
    assert _configure(client, admin_headers, "postgres", host="corp.example")[0].status_code == 422
    assert _configure(client, admin_headers, "mongodb", host="orders-db")[0].status_code == 200
    ev = client.get("/api/v1/audit?action=connector.configure&status=failure", headers=admin_headers).json()
    assert ev["total"] >= 2


def test_metadata_address_is_always_blocked(client, admin_headers, policy):
    policy("")
    r, _ = _configure(client, admin_headers, "postgres", host="169.254.169.254")
    assert r.status_code == 422 and "metadata" in r.json()["error"]["message"]
    r, _ = _configure(client, admin_headers, "rest_api", base_url="http://169.254.169.254/latest")
    assert r.status_code == 422


def test_tls_required(client, admin_headers, policy):
    policy("", tls=True)
    r, _ = _configure(client, admin_headers, "postgres", sslmode="prefer")
    assert r.status_code == 422 and "SSL mode" in r.json()["error"]["message"]
    assert _configure(client, admin_headers, "postgres", sslmode="verify-full")[0].status_code == 200
    assert _configure(client, admin_headers, "mongodb")[0].status_code == 422
    assert _configure(client, admin_headers, "mongodb", tls=True)[0].status_code == 200
    assert _configure(client, admin_headers, "rest_api")[0].status_code == 422
    assert _configure(client, admin_headers, "rest_api", base_url="https://invoices.example")[0].status_code == 200


def test_policy_is_rechecked_on_every_connection(client, admin_headers, policy, fake_sources):
    policy("")
    r, c = _configure(client, admin_headers, "postgres")
    assert r.status_code == 200
    policy("somewhere-else")
    res = client.post(f"/api/v1/connectors/{c['id']}/test", headers=admin_headers).json()
    assert res["ok"] is False and res["details"]["kind"] == "policy"


def test_tls_default_depends_on_environment(monkeypatch):
    s = _settings()
    monkeypatch.setattr(s, "connector_require_tls", None)
    monkeypatch.setattr(s, "app_env", "production")
    assert s.tls_required is True and s.secure_cookies is True
    monkeypatch.setattr(s, "app_env", "development")
    assert s.tls_required is False


# -- Key rotation -----------------------------------------------------------------------------

def test_key_rotation(client, admin_headers, monkeypatch):
    from pydantic import SecretStr

    from scripts.rotate_secrets import rotate

    _configure(client, admin_headers, "postgres")
    s = _settings()
    old = s.connector_secret_key
    monkeypatch.setattr(s, "connector_secret_key", SecretStr("a-brand-new-key-for-connector-secrets-0001"))
    db = get_sessionmaker()()
    stored = db.scalar(select(ConnectorConfig).where(ConnectorConfig.encrypted_secret.is_not(None)))
    with pytest.raises(Exception):
        decrypt_secrets(stored.encrypted_secret)
    monkeypatch.setattr(s, "connector_secret_key_previous", old)
    assert decrypt_secrets(stored.encrypted_secret) == {"password": "pg-secret-value"}
    db.close()

    assert rotate() == (1, 0)
    monkeypatch.setattr(s, "connector_secret_key_previous", None)
    db = get_sessionmaker()()
    stored = db.get(ConnectorConfig, stored.id)
    assert decrypt_secrets(stored.encrypted_secret) == {"password": "pg-secret-value"}
    assert encrypt_secrets({"a": "b"}) != stored.encrypted_secret
    db.close()


# -- Audit ------------------------------------------------------------------------------------

def test_audit_filters_and_facets(client, admin_headers, manager_headers):
    client.post("/api/v1/auth/login", json={"email": MANAGER[0], "password": "wrong"})
    failures = client.get("/api/v1/audit?action=auth.login&status=failure", headers=admin_headers).json()
    assert failures["total"] == 1 and failures["items"][0]["actor_label"] == MANAGER[0]
    prefix = client.get("/api/v1/audit?action=auth.", headers=admin_headers).json()
    assert prefix["total"] >= 3 and all(e["action"].startswith("auth.") for e in prefix["items"])
    mine = client.get(f"/api/v1/audit?actor={MANAGER[0].upper()}", headers=admin_headers).json()
    assert all(e["actor_label"] == MANAGER[0] for e in mine["items"]) and mine["total"] >= 2
    facets = client.get("/api/v1/audit/facets", headers=admin_headers).json()
    assert "auth.login" in facets["actions"] and MANAGER[0] in facets["actors"]
    assert client.get("/api/v1/audit/facets", headers=manager_headers).status_code == 403
    assert client.get("/api/v1/audit?status=bogus", headers=admin_headers).status_code == 422


def test_audit_export_csv_is_safe_and_audited(client, admin_headers, manager_headers):
    client.post("/api/v1/auth/login", json={"email": "=cmd|' /C calc'!A0@x.io", "password": "x"})
    r = client.get("/api/v1/audit/export.csv?action=auth.", headers=admin_headers)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][:3] == ["time", "user", "action"] and len(rows) >= 3
    assert all(not row[1].startswith("=") for row in rows[1:])
    assert client.get("/api/v1/audit/export.csv", headers=manager_headers).status_code == 403
    assert client.get("/api/v1/audit?action=audit.export", headers=admin_headers).json()["total"] == 1


def test_run_inspection_links_audit_to_run(client, admin_headers, ready):
    run = ask(client, admin_headers)["run"]
    events = client.get(f"/api/v1/audit?run_id={run['id']}", headers=admin_headers).json()["items"]
    assert {e["action"] for e in events} == {"agent.run", "mcp.tool_call"}
    detail = client.get(f"/api/v1/agent/runs/{run['id']}", headers=admin_headers).json()
    assert len(detail["tool_invocations"]) == 3


# -- Production settings and headers ---------------------------------------------------------

def test_production_refuses_unsafe_defaults(monkeypatch):
    from app.main import create_app

    from pydantic import SecretStr

    s = _settings()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "jwt_secret", SecretStr("change-me-in-env"))
    problems = s.production_problems()
    assert any("JWT_SECRET" in p for p in problems)
    assert any("CONNECTOR_SECRET_KEY" in p for p in problems)
    assert any("CONNECTOR_ALLOWED_HOSTS" in p for p in problems)
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        create_app()


def test_production_starts_with_safe_settings(monkeypatch):
    from pydantic import SecretStr

    from app.main import create_app

    s = _settings()
    monkeypatch.setattr(s, "app_env", "production")
    monkeypatch.setattr(s, "jwt_secret", SecretStr("x" * 48))
    monkeypatch.setattr(s, "connector_secret_key", SecretStr("y" * 48))
    monkeypatch.setattr(s, "connector_allowed_hosts", "db.client.example")
    monkeypatch.setattr(s, "cors_origins", "https://nexora.client.example")
    assert s.production_problems() == []
    prod = create_app()
    assert prod.docs_url is None and prod.openapi_url is None


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"


def test_permission_enum_is_fully_described():
    from app.core.permissions import DESCRIPTIONS

    assert set(DESCRIPTIONS) == set(Permission)
    assert P.tools_govern not in ROLE_PERMISSIONS[Role.manager]


# -- Command-line administration ---------------------------------------------------------------

def test_bootstrap_and_user_cli(client, monkeypatch):
    from scripts import bootstrap, users

    with pytest.raises(SystemExit):
        bootstrap.check_password("short")
    with pytest.raises(SystemExit):
        bootstrap.check_password("alllowercase123")
    created = bootstrap.bootstrap("Acme Traders", "it@acme.example", "Acme IT", "Str0ngPassword!", "UTC", "USD")
    assert "organization" in created and "user:admin" in created and "workflow:high_value_unpaid" in created
    assert bootstrap.bootstrap("Acme Traders", "it@acme.example", "Acme IT", "Str0ngPassword!", "UTC", "USD") == []
    headers = login(client, ("it@acme.example", "Str0ngPassword!"))
    assert client.get("/api/v1/org", headers=headers).json()["name"] == "Acme Traders"

    monkeypatch.setenv("NEW_USER_PASSWORD", "An0therStrongOne")
    assert users.main(["add", "--email", "ops@acme.example", "--name", "Ops", "--role", "manager",
                       "--org", "acme-traders"]) == 0
    m = login(client, ("ops@acme.example", "An0therStrongOne"))
    assert users.main(["disable", "--email", "ops@acme.example"]) == 0
    assert client.get("/api/v1/org", headers=m).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "ops@acme.example", "password": "An0therStrongOne"})
    assert r.status_code == 401
    assert users.main(["enable", "--email", "ops@acme.example"]) == 0
    login(client, ("ops@acme.example", "An0therStrongOne"))
