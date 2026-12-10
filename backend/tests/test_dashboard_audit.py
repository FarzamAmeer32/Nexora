def test_dashboard_summary_is_honest(client, admin_headers):
    r = client.get("/api/v1/dashboard/summary", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    metrics = {m["key"]: m for m in body["metrics"]}
    assert metrics["connected_sources"]["value"] == 0
    assert metrics["connected_sources"]["origin"] == "live"
    # v0.2: validation and ontology metrics are live counts, not placeholders.
    assert metrics["validated_records"]["origin"] == "live"
    assert metrics["validated_records"]["value"] == 0
    assert metrics["ontology_concepts"] == {**metrics["ontology_concepts"], "value": 3, "origin": "live"}
    # v0.3: the seeded workflow is a live count.
    assert metrics["active_workflows"] == {**metrics["active_workflows"], "value": 1, "origin": "live"}
    assert body["data_overview"]["approved_mappings"] == 0
    assert len(body["connector_health"]) == 3
    assert body["recent_agent_runs"]["items"] == []
    assert any(a["action"] == "auth.login" for a in body["recent_activity"])


def test_audit_admin_only(client, manager_headers):
    assert client.get("/api/v1/audit", headers=manager_headers).status_code == 403


def test_audit_is_tenant_scoped(client, admin_headers, other_headers):
    items = client.get("/api/v1/audit", headers=other_headers).json()["items"]
    assert all(e["actor_label"] != "admin@nexora.local" for e in items)


def test_audit_has_no_update_or_delete_routes(client, admin_headers):
    eid = client.get("/api/v1/audit", headers=admin_headers).json()["items"][0]["id"]
    assert client.delete(f"/api/v1/audit/{eid}", headers=admin_headers).status_code in (404, 405)
    assert client.put(f"/api/v1/audit/{eid}", json={}, headers=admin_headers).status_code in (404, 405)


def test_failed_login_is_audited(client, admin_headers):
    client.post("/api/v1/auth/login", json={"email": "admin@nexora.local", "password": "nope"})
    items = client.get("/api/v1/audit", headers=admin_headers).json()["items"]
    assert any(e["action"] == "auth.login" and e["status"] == "failure" for e in items)
