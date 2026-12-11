"""Tenant isolation: an administrator of another organization can never see or touch
this organization's connectors, schemas, records, mappings, entities, agent runs,
conversations, workflows, tool policies, sessions or audit events."""
from sqlalchemy import select

from app.db.models import AuditEvent, Organization, Role, User
from app.db.session import get_sessionmaker
from app.mcp import gateway
from app.mcp.context import ToolContext
from tests.conftest import OTHER
from tests.test_agent import agent_sources, ask, ready  # noqa: F401  (fixtures)


def _ids(client, headers):
    """Create one of everything in the demo organization and return the ids."""
    run = ask(client, headers)
    wf = client.post("/api/v1/workflows/high_value_unpaid/run", json={"purchase_threshold": 150000}, headers=headers)
    assert wf.status_code == 200
    schemas = client.get("/api/v1/schemas", headers=headers).json()
    mappings = client.get("/api/v1/mappings", headers=headers).json()
    ontology = client.get("/api/v1/ontology", headers=headers).json()
    connectors = client.get("/api/v1/connectors", headers=headers).json()
    session = client.get("/api/v1/auth/sessions", headers=headers).json()[0]
    return {
        "run": run["run"]["id"], "conversation": run["conversation"]["id"], "workflow_run": wf.json()["id"],
        "schema": schemas[0]["id"], "mapping": mappings[0]["id"], "concept": ontology["concepts"][0]["id"],
        "relationship": ontology["relationships"][0]["id"], "connector": connectors[0]["id"],
        "session": session["id"], "dataset": schemas[0]["dataset"],
    }


def test_other_org_sees_none_of_our_data(client, admin_headers, other_headers, ready):
    ids = _ids(client, admin_headers)
    o = other_headers
    get = lambda path: client.get(f"/api/v1{path}", headers=o)  # noqa: E731

    connectors = get("/connectors").json()
    assert [c["name"] for c in connectors] == ["Other secret DB"]
    assert get("/schemas").json() == []
    assert get("/mappings").json() == []
    assert get(f"/records?connector_id={ids['connector']}&dataset={ids['dataset']}").status_code == 404
    entities = get("/entities?concept=Customer")
    assert entities.status_code == 404 or entities.json()["total"] == 0
    assert get("/agent/runs").json() == []
    assert get("/agent/conversations").json() == []
    assert all(w["key"] != "high_value_unpaid" or w["last_run_id"] is None for w in get("/workflows").json())
    audit = get("/audit?limit=200").json()["items"]
    assert all(e["actor_label"] == OTHER[0] for e in audit)
    assert get("/dashboard/summary").status_code == 200
    assert ids["concept"] not in {c["id"] for c in get("/ontology").json()["concepts"]}


def test_other_org_cannot_reach_our_objects_by_id(client, admin_headers, other_headers, ready):
    ids = _ids(client, admin_headers)
    o = other_headers
    not_found = [
        ("GET", f"/connectors/{ids['connector']}"),
        ("GET", f"/connectors/{ids['connector']}/status"),
        ("POST", f"/connectors/{ids['connector']}/test"),
        ("POST", f"/connectors/{ids['connector']}/sync"),
        ("GET", f"/connectors/{ids['connector']}/datasets/{ids['dataset']}/preview"),
        ("GET", f"/schemas/{ids['schema']}"),
        ("PATCH", f"/schemas/{ids['schema']}"),
        ("POST", f"/mappings/{ids['mapping']}/approve"),
        ("POST", f"/mappings/{ids['mapping']}/reject"),
        ("GET", f"/ontology/concepts/{ids['concept']}"),
        ("DELETE", f"/ontology/concepts/{ids['concept']}"),
        ("DELETE", f"/ontology/relationships/{ids['relationship']}"),
        ("GET", f"/agent/runs/{ids['run']}"),
        ("GET", f"/agent/conversations/{ids['conversation']}"),
        ("GET", f"/agent/runs/{ids['workflow_run']}"),
        ("POST", f"/auth/sessions/{ids['session']}/revoke"),
    ]
    for method, path in not_found:
        body = {"rules": {}} if method == "PATCH" else {}
        r = client.request(method, f"/api/v1{path}", json=body, headers=o)
        assert r.status_code in (404, 422), (method, path, r.status_code, r.text)
        assert r.status_code != 422 or method == "PATCH", (method, path)

    # Continuing our conversation from the other org starts nothing in ours.
    r = client.post("/api/v1/agent/chat", json={"question": "hi", "conversation_id": ids["conversation"]}, headers=o)
    assert r.status_code == 404
    # Our session is still alive.
    assert client.get("/api/v1/org", headers=admin_headers).status_code == 200


def test_mcp_tools_only_return_the_callers_org(client, admin_headers, ready):
    db = get_sessionmaker()()
    other = db.scalar(select(Organization).where(Organization.slug == "other-org"))
    user = db.scalar(select(User).where(User.organization_id == other.id))
    db.close()
    ctx = ToolContext(org_id=other.id, user_id=user.id, role=Role.admin, actor_label=user.email)
    env = gateway.call_tool("lookup_customers", {"customer_id": "C-1001"}, ctx)
    assert env["ok"] is False
    assert env["error"]["code"] in ("concept_missing", "no_approved_mappings")
    # Recorded against the caller's organization, not ours.
    db = get_sessionmaker()()
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "mcp.tool_call",
                                             AuditEvent.actor_label == user.email)).all()
    assert ev and all(e.organization_id == other.id for e in ev)
    db.close()


def test_tool_usage_and_policies_are_per_org(client, admin_headers, other_headers, ready):
    ask(client, admin_headers)
    ours = {t["name"]: t["usage"]["calls_7d"] for t in client.get("/api/v1/governance/tools", headers=admin_headers).json()}
    theirs = {t["name"]: t["usage"]["calls_7d"] for t in client.get("/api/v1/governance/tools", headers=other_headers).json()}
    assert ours["lookup_customers"] >= 1 and theirs == {"lookup_customers": 0, "lookup_orders": 0, "lookup_invoices": 0}


def test_audit_facets_and_export_are_per_org(client, admin_headers, other_headers, ready):
    ask(client, admin_headers)
    facets = client.get("/api/v1/audit/facets", headers=other_headers).json()
    assert "agent.run" not in facets["actions"] and facets["actors"] == [OTHER[0]]
    csv_text = client.get("/api/v1/audit/export.csv", headers=other_headers).text
    assert "admin@nexora.local" not in csv_text and "agent.run" not in csv_text
