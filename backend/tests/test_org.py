def test_get_org(client, admin_headers):
    r = client.get("/api/v1/org", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == "nexora-demo"
    assert body["workspace_code"] == "NXR-DEMO-001"
    assert body["settings"]["currency"] == "PKR"
    assert body["member_count"] == 2


def test_admin_can_rename_org(client, admin_headers):
    r = client.patch("/api/v1/org", json={"name": "Nexora Pakistan"}, headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Nexora Pakistan"


def test_manager_cannot_update_org(client, manager_headers):
    r = client.patch("/api/v1/org", json={"name": "Hacked"}, headers=manager_headers)
    assert r.status_code == 403


def test_org_is_tenant_scoped(client, other_headers):
    assert client.get("/api/v1/org", headers=other_headers).json()["slug"] == "other-org"
