"""End-to-end data pipeline over the API, using fake source systems:
configure -> test -> discover (schema registry) -> suggest mappings -> sync
(validation) -> approve mappings -> normalized entities."""
from tests.conftest import CONFIGS, approve_all, connectors_by_type, setup_all_sources

from app.integrations.base import ConnectorError


def test_configure_stores_secrets_encrypted_and_hides_them(client, admin_headers, fake_sources):
    pg = connectors_by_type(client, admin_headers)["postgres"]
    r = client.put(f"/api/v1/connectors/{pg['id']}/config", json=CONFIGS["postgres"], headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "untested"
    assert body["settings"]["host"] == "customers-db" and body["settings"]["schema"] == "crm"
    assert body["secrets_set"] == ["password"]
    assert "pg-secret-value" not in r.text
    # Not stored in plain text either.
    from app.db.models import ConnectorConfig
    from app.db.session import get_sessionmaker
    db = get_sessionmaker()()
    row = db.get(ConnectorConfig, __import__("uuid").UUID(pg["id"]))
    assert "pg-secret-value" not in str(row.settings) and "pg-secret-value" not in row.encrypted_secret
    db.close()
    # The audit log records which fields changed, never the values.
    audit = client.get("/api/v1/audit", headers=admin_headers).text
    assert "pg-secret-value" not in audit


def test_secret_kept_when_omitted(client, admin_headers, fake_sources):
    pg = connectors_by_type(client, admin_headers)["postgres"]
    client.put(f"/api/v1/connectors/{pg['id']}/config", json=CONFIGS["postgres"], headers=admin_headers)
    cfg = {**CONFIGS["postgres"], "secrets": {}}
    r = client.put(f"/api/v1/connectors/{pg['id']}/config", json=cfg, headers=admin_headers)
    assert r.json()["secrets_set"] == ["password"]


def test_config_validation(client, admin_headers):
    by_type = connectors_by_type(client, admin_headers)
    rest = by_type["rest_api"]
    bad_method = {**CONFIGS["rest_api"], "settings": {**CONFIGS["rest_api"]["settings"],
                  "endpoints": [{"name": "x", "path": "/x", "method": "POST"}]}}
    assert client.put(f"/api/v1/connectors/{rest['id']}/config", json=bad_method, headers=admin_headers).status_code == 422
    abs_path = {**CONFIGS["rest_api"], "settings": {**CONFIGS["rest_api"]["settings"],
                "endpoints": [{"name": "x", "path": "http://evil.example/x"}]}}
    assert client.put(f"/api/v1/connectors/{rest['id']}/config", json=abs_path, headers=admin_headers).status_code == 422
    creds_in_url = {**CONFIGS["rest_api"], "settings": {**CONFIGS["rest_api"]["settings"],
                    "base_url": "http://user:pw@invoice-api"}}
    assert client.put(f"/api/v1/connectors/{rest['id']}/config", json=creds_in_url,
                      headers=admin_headers).status_code == 422
    # Wrong type for this connector
    r = client.put(f"/api/v1/connectors/{rest['id']}/config", json=CONFIGS["postgres"], headers=admin_headers)
    assert r.status_code == 422 and r.json()["error"]["code"] == "type_mismatch"


def test_manager_cannot_configure_or_run(client, manager_headers, admin_headers, fake_sources):
    pg = connectors_by_type(client, admin_headers)["postgres"]
    assert client.put(f"/api/v1/connectors/{pg['id']}/config", json=CONFIGS["postgres"],
                      headers=manager_headers).status_code == 403
    for action in ("test", "discover", "sync"):
        assert client.post(f"/api/v1/connectors/{pg['id']}/{action}", headers=manager_headers).status_code == 403


def test_test_requires_configuration(client, admin_headers, fake_sources):
    pg = connectors_by_type(client, admin_headers)["postgres"]
    assert client.post(f"/api/v1/connectors/{pg['id']}/test", headers=admin_headers).status_code == 409


def test_connection_failure_is_reported_not_faked(client, admin_headers, fake_sources):
    pg = connectors_by_type(client, admin_headers)["postgres"]
    client.put(f"/api/v1/connectors/{pg['id']}/config", json=CONFIGS["postgres"], headers=admin_headers)
    fake_sources.fail_with = ConnectorError("Authentication failed. Check the username and password.", kind="auth")
    r = client.post(f"/api/v1/connectors/{pg['id']}/test", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["ok"] is False and r.json()["status"] == "failed"
    status = client.get(f"/api/v1/connectors/{pg['id']}/status", headers=admin_headers).json()
    assert status["healthy"] is False and "Authentication failed" in status["status_message"]
    # Discover surfaces the failure as a 502 with a safe message.
    r = client.post(f"/api/v1/connectors/{pg['id']}/discover", headers=admin_headers)
    assert r.status_code == 502 and r.json()["error"]["code"] == "connector_auth"
    failures = [e for e in client.get("/api/v1/audit", headers=admin_headers).json()["items"] if e["status"] == "failure"]
    assert {e["action"] for e in failures} >= {"connector.test", "connector.discover"}


def test_discovery_registers_versioned_schemas_and_suggests_mappings(client, admin_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    schemas = {s["dataset"]: s for s in client.get("/api/v1/schemas", headers=admin_headers).json()}
    assert set(schemas) == {"clients", "purchases", "invoices"}
    assert all(s["version"] == 1 for s in schemas.values())
    # Rediscovery with no change keeps the version.
    r = client.post(f"/api/v1/connectors/{by_type['postgres']['id']}/discover", headers=admin_headers).json()
    assert r["datasets"][0]["change"] == "unchanged" and r["suggestions_created"] == 0

    mappings = client.get("/api/v1/mappings", headers=admin_headers).json()
    pairs = {(m["dataset"], m["source_field"]): f"{m['concept_name']}.{m['property_name']}" for m in mappings}
    assert pairs[("clients", "client_id")] == "Customer.customer_id"
    assert pairs[("clients", "full_name")] == "Customer.name"
    assert pairs[("purchases", "client_ref")] == "Order.customer_id"
    assert pairs[("purchases", "total_amount")] == "Order.amount"
    assert pairs[("invoices", "accountHolderId")] == "Invoice.customer_id"
    assert pairs[("invoices", "amountDue")] == "Invoice.amount"
    assert all(m["status"] == "suggested" for m in mappings)
    assert all(m["rationale"] for m in mappings)


def test_sync_validates_records_and_preserves_originals(client, admin_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    mongo = by_type["mongodb"]
    page = client.get(f"/api/v1/records?connector_id={mongo['id']}&dataset=purchases", headers=admin_headers).json()
    assert page["total"] == 3
    bad = [r for r in page["items"] if r["validation_status"] == "invalid"]
    assert len(bad) == 1
    assert bad[0]["payload"]["total_amount"] == "pending"  # original kept as-is
    assert bad[0]["validation_errors"][0]["kind"] == "wrong_type"
    assert bad[0]["validation_errors"][0]["field"] == "total_amount"

    pg = by_type["postgres"]
    page = client.get(f"/api/v1/records?connector_id={pg['id']}&dataset=clients&validation_status=invalid",
                      headers=admin_headers).json()
    assert page["total"] == 1 and page["items"][0]["validation_errors"][0]["kind"] == "missing_required"

    summary = client.get("/api/v1/dashboard/summary", headers=admin_headers).json()
    metrics = {m["key"]: m for m in summary["metrics"]}
    assert metrics["connected_sources"]["value"] == 3
    assert metrics["validated_records"]["value"] == 6  # 2 + 2 + 2 valid
    assert summary["data_overview"]["invalid_records"] == 2
    assert summary["data_overview"]["datasets"] == 3


def test_resync_is_idempotent(client, admin_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    r = client.post(f"/api/v1/connectors/{by_type['mongodb']['id']}/sync", headers=admin_headers).json()
    assert r["datasets"][0]["stored"] == 3 and r["datasets"][0]["removed"] == 0
    page = client.get(f"/api/v1/records?connector_id={by_type['mongodb']['id']}&dataset=purchases",
                      headers=admin_headers).json()
    assert page["total"] == 3


def test_only_approved_mappings_produce_entities(client, admin_headers, manager_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    assert client.get("/api/v1/entities?concept=Order", headers=admin_headers).json()["total"] == 0
    approve_all(client, admin_headers)
    orders = client.get("/api/v1/entities?concept=Order", headers=manager_headers).json()
    assert orders["total"] == 2  # the invalid record is not normalized
    by_id = {e["properties"]["order_id"]: e for e in orders["items"]}
    # 'c-1001 ' from the source is normalized to the canonical identifier.
    assert by_id["PO-2"]["properties"]["customer_id"] == "C-1001"
    assert by_id["PO-2"]["properties"]["amount"] == 55000.5
    assert by_id["PO-2"]["lineage"]["customer_id"] == "client_ref"
    assert by_id["PO-2"]["source"]["dataset"] == "purchases" and by_id["PO-2"]["source"]["source_key"] == "a2"
    customers = client.get("/api/v1/entities?concept=customer", headers=admin_headers).json()
    assert {e["properties"]["customer_id"] for e in customers["items"]} == {"C-1001", "C-1002"}
    invoices = client.get("/api/v1/entities?concept=Bill", headers=admin_headers)
    assert invoices.status_code == 404  # aliases are not concept names
    invoices = client.get("/api/v1/entities?concept=Invoice", headers=admin_headers).json()
    assert {e["properties"]["status"] for e in invoices["items"]} == {"paid", "unpaid"}


def test_rejecting_an_approved_mapping_revokes_it(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    approve_all(client, admin_headers)
    m = next(m for m in client.get("/api/v1/mappings?status=approved", headers=admin_headers).json()
             if m["source_field"] == "amountDue")
    r = client.post(f"/api/v1/mappings/{m['id']}/reject", json={"note": "wrong field"}, headers=admin_headers)
    assert r.json()["status"] == "rejected" and r.json()["review_note"] == "wrong field"
    # amount is required on Invoice, so the invoices are now incomplete and drop out of the canonical view.
    assert client.get("/api/v1/entities?concept=Invoice", headers=admin_headers).json()["total"] == 0
    inc = client.get("/api/v1/entities?concept=Invoice&include_incomplete=true", headers=admin_headers).json()
    assert inc["total"] == 2 and "amount" in inc["items"][0]["issues"][0]["message"]
    actions = [e["action"] for e in client.get("/api/v1/audit", headers=admin_headers).json()["items"]]
    assert "mapping.revoke" in actions and "mapping.approve" in actions


def test_edit_mapping_needs_reapproval(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    concepts = {c["name"]: c for c in client.get("/api/v1/ontology", headers=admin_headers).json()["concepts"]}
    m = next(m for m in client.get("/api/v1/mappings", headers=admin_headers).json() if m["source_field"] == "city")
    client.post(f"/api/v1/mappings/{m['id']}/approve", json={}, headers=admin_headers)
    r = client.patch(f"/api/v1/mappings/{m['id']}", headers=admin_headers,
                     json={"concept_id": concepts["Customer"]["id"], "property_name": "segment"})
    assert r.status_code == 200 and r.json()["status"] == "suggested" and r.json()["property_name"] == "segment"
    bad = client.patch(f"/api/v1/mappings/{m['id']}", headers=admin_headers,
                       json={"concept_id": concepts["Customer"]["id"], "property_name": "nope"})
    assert bad.status_code == 422


def test_dataset_maps_to_one_concept(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    concepts = {c["name"]: c for c in client.get("/api/v1/ontology", headers=admin_headers).json()["concepts"]}
    maps = [m for m in client.get("/api/v1/mappings", headers=admin_headers).json() if m["dataset"] == "clients"]
    client.post(f"/api/v1/mappings/{maps[0]['id']}/approve", json={}, headers=admin_headers)
    other = maps[1]
    client.patch(f"/api/v1/mappings/{other['id']}", headers=admin_headers,
                 json={"concept_id": concepts["Order"]["id"], "property_name": "channel"})
    r = client.post(f"/api/v1/mappings/{other['id']}/approve", json={}, headers=admin_headers)
    assert r.status_code == 409 and "one concept" in r.json()["error"]["message"]


def test_manual_mapping_for_unmapped_field(client, admin_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    concepts = {c["name"]: c for c in client.get("/api/v1/ontology", headers=admin_headers).json()["concepts"]}
    body = {"connector_id": by_type["mongodb"]["id"], "dataset": "purchases", "source_field": "client_ref",
            "concept_id": concepts["Order"]["id"], "property_name": "customer_id"}
    assert client.post("/api/v1/mappings", json=body, headers=admin_headers).status_code == 409  # already mapped
    body["source_field"] = "missing_field"
    assert client.post("/api/v1/mappings", json=body, headers=admin_headers).status_code == 404


def test_manager_cannot_review_mappings(client, admin_headers, manager_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    m = client.get("/api/v1/mappings", headers=manager_headers).json()[0]
    assert client.post(f"/api/v1/mappings/{m['id']}/approve", json={}, headers=manager_headers).status_code == 403
    assert client.post(f"/api/v1/mappings/{m['id']}/reject", json={}, headers=manager_headers).status_code == 403
    assert client.get("/api/v1/records?connector_id=" + m["connector_id"] + "&dataset=x",
                      headers=manager_headers).status_code == 403


def test_schema_edit_creates_version_and_revalidates(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    s = next(s for s in client.get("/api/v1/schemas", headers=admin_headers).json() if s["dataset"] == "clients")
    assert s["stats"]["invalid"] == 1
    # Relax full_name to optional: the record with a missing name becomes valid.
    r = client.patch(f"/api/v1/schemas/{s['id']}", headers=admin_headers,
                     json={"fields": [{"name": "full_name", "type": "string", "required": False}]})
    assert r.status_code == 200
    detail = r.json()
    assert detail["version"] == 2 and detail["origin"] == "edited"
    assert detail["stats"]["invalid"] == 0 and detail["stats"]["valid"] == 3
    assert [v["version"] for v in detail["versions"]] == [2, 1]
    # The old version cannot be edited any more.
    r = client.patch(f"/api/v1/schemas/{s['id']}", headers=admin_headers,
                     json={"fields": [{"name": "city", "type": "string", "required": True}]})
    assert r.status_code == 409


def test_validate_sample_record(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    s = next(s for s in client.get("/api/v1/schemas", headers=admin_headers).json() if s["dataset"] == "purchases")
    r = client.post(f"/api/v1/schemas/{s['id']}/validate", headers=admin_headers,
                    json={"record": {"order_no": "PO-9", "total_amount": "12"}})
    kinds = {(e["field"], e["kind"]) for e in r.json()["errors"]}
    assert ("total_amount", "wrong_type") in kinds and ("client_ref", "missing_required") in kinds


def test_schema_detail_shows_field_mappings(client, admin_headers, fake_sources):
    setup_all_sources(client, admin_headers)
    s = next(s for s in client.get("/api/v1/schemas", headers=admin_headers).json() if s["dataset"] == "invoices")
    detail = client.get(f"/api/v1/schemas/{s['id']}", headers=admin_headers).json()
    f = next(f for f in detail["fields"] if f["name"] == "accountHolderId")
    assert f["mapping"]["concept_name"] == "Invoice" and f["mapping"]["property_name"] == "customer_id"
    assert detail["json_schema"]["required"]


def test_tenant_isolation_for_registry_and_mappings(client, admin_headers, other_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    assert client.get("/api/v1/schemas", headers=other_headers).json() == []
    assert client.get("/api/v1/mappings", headers=other_headers).json() == []
    s = client.get("/api/v1/schemas", headers=admin_headers).json()[0]
    assert client.get(f"/api/v1/schemas/{s['id']}", headers=other_headers).status_code == 404
    m = client.get("/api/v1/mappings", headers=admin_headers).json()[0]
    assert client.post(f"/api/v1/mappings/{m['id']}/approve", json={}, headers=other_headers).status_code == 404
    r = client.get(f"/api/v1/records?connector_id={by_type['postgres']['id']}&dataset=clients", headers=other_headers)
    assert r.status_code == 404
    assert client.post(f"/api/v1/connectors/{by_type['postgres']['id']}/sync", headers=other_headers).status_code == 404


def test_preview_only_for_discovered_datasets(client, admin_headers, fake_sources):
    by_type = setup_all_sources(client, admin_headers)
    pg = by_type["postgres"]
    r = client.get(f"/api/v1/connectors/{pg['id']}/datasets/clients/preview?limit=2", headers=admin_headers)
    assert r.status_code == 200 and len(r.json()["records"]) == 2
    r = client.get(f"/api/v1/connectors/{pg['id']}/datasets/pg_shadow/preview", headers=admin_headers)
    assert r.status_code == 404
