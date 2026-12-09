def test_lists_three_unconfigured_connectors(client, admin_headers):
    r = client.get("/api/v1/connectors", headers=admin_headers)
    assert r.status_code == 200
    items = r.json()
    assert sorted(c["type"] for c in items) == ["mongodb", "postgres", "rest_api"]
    # No fake success: nothing is connected until an admin configures and tests it.
    assert all(c["status"] == "not_configured" for c in items)
    for c in items:
        actions = {a["key"]: a for a in c["actions"]}
        assert actions["configure"]["enabled"] is True
        assert actions["test"]["enabled"] is False and "Configure" in actions["test"]["reason"]
        assert actions["sync"]["enabled"] is False


def test_connector_status(client, admin_headers):
    cid = client.get("/api/v1/connectors", headers=admin_headers).json()[0]["id"]
    r = client.get(f"/api/v1/connectors/{cid}/status", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["healthy"] is False


def test_cannot_read_other_tenant_connector(client, admin_headers, other_headers):
    other_id = client.get("/api/v1/connectors", headers=other_headers).json()[0]["id"]
    assert client.get(f"/api/v1/connectors/{other_id}", headers=admin_headers).status_code == 404
    ids = [c["id"] for c in client.get("/api/v1/connectors", headers=admin_headers).json()]
    assert other_id not in ids


def test_secret_settings_never_returned(client, other_headers):
    c = client.get("/api/v1/connectors", headers=other_headers).json()[0]
    assert "password" not in c["settings"]
    assert "encrypted_secret" not in c


def test_manager_sees_admin_only_reason(client, manager_headers):
    c = client.get("/api/v1/connectors", headers=manager_headers).json()[0]
    assert all(not a["enabled"] and "administrators" in a["reason"] for a in c["actions"])
