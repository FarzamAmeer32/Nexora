def _ontology(client, headers):
    return client.get("/api/v1/ontology", headers=headers).json()


def _concepts(client, headers):
    return {c["name"]: c for c in _ontology(client, headers)["concepts"]}


def test_default_ontology(client, manager_headers):
    o = _ontology(client, manager_headers)
    concepts = {c["name"]: c for c in o["concepts"]}
    assert set(concepts) == {"Customer", "Order", "Invoice"}
    assert concepts["Customer"]["aliases"] == ["Client", "Account Holder"]
    assert concepts["Order"]["aliases"] == ["Purchase"] and concepts["Invoice"]["aliases"] == ["Bill"]
    rels = {(r["name"], r["source_concept_id"], r["target_concept_id"]) for r in o["relationships"]}
    assert ("has orders", concepts["Customer"]["id"], concepts["Order"]["id"]) in rels
    assert ("has invoices", concepts["Customer"]["id"], concepts["Invoice"]["id"]) in rels


def test_create_edit_delete_concept(client, admin_headers):
    r = client.post("/api/v1/ontology/concepts", headers=admin_headers, json={
        "name": "Product", "aliases": ["Item", "SKU"],
        "properties": [{"name": "product_id", "type": "identifier", "required": True, "is_key": True}]})
    assert r.status_code == 201
    cid = r.json()["id"]
    r = client.patch(f"/api/v1/ontology/concepts/{cid}", headers=admin_headers,
                     json={"name": "Catalog Item", "aliases": ["Item", "SKU", "Product"]})
    assert r.status_code == 200 and r.json()["name"] == "Catalog Item"
    assert client.delete(f"/api/v1/ontology/concepts/{cid}", headers=admin_headers).status_code == 204
    assert "Catalog Item" not in _concepts(client, admin_headers)


def test_alias_clash_rejected(client, admin_headers):
    r = client.post("/api/v1/ontology/concepts", headers=admin_headers, json={"name": "Vendor", "aliases": ["client"]})
    assert r.status_code == 409 and "Customer" in r.json()["error"]["message"]
    c = _concepts(client, admin_headers)["Order"]
    r = client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers, json={"aliases": ["Bill"]})
    assert r.status_code == 409


def test_cannot_delete_concept_with_relationships(client, admin_headers):
    c = _concepts(client, admin_headers)["Customer"]
    r = client.delete(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers)
    assert r.status_code == 409 and "relationships" in r.json()["error"]["message"]


def test_cannot_remove_property_used_by_relationship(client, admin_headers):
    c = _concepts(client, admin_headers)["Order"]
    props = [p for p in c["properties"] if p["name"] != "customer_id"]
    r = client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers, json={"properties": props})
    assert r.status_code == 409


def test_property_rules(client, admin_headers):
    c = _concepts(client, admin_headers)["Order"]
    props = c["properties"] + [{"name": "amount", "type": "number"}]
    assert client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers,
                        json={"properties": props}).status_code == 422
    props = c["properties"] + [{"name": "Bad Name", "type": "string"}]
    assert client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers,
                        json={"properties": props}).status_code == 422
    props = c["properties"] + [{"name": "discount", "type": "number"}]
    r = client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers, json={"properties": props})
    assert r.status_code == 200 and any(p["name"] == "discount" for p in r.json()["properties"])


def test_relationship_crud(client, admin_headers):
    c = _concepts(client, admin_headers)
    body = {"source_concept_id": c["Order"]["id"], "target_concept_id": c["Invoice"]["id"], "name": "billed by",
            "cardinality": "one_to_one", "source_property": "order_id", "target_property": "invoice_id"}
    r = client.post("/api/v1/ontology/relationships", headers=admin_headers, json=body)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert client.post("/api/v1/ontology/relationships", headers=admin_headers, json=body).status_code == 409
    r = client.patch(f"/api/v1/ontology/relationships/{rid}", headers=admin_headers,
                     json={"name": "settled by", "cardinality": "one_to_many"})
    assert r.json()["name"] == "settled by" and r.json()["cardinality"] == "one_to_many"
    r = client.patch(f"/api/v1/ontology/relationships/{rid}", headers=admin_headers, json={"source_property": "nope"})
    assert r.status_code == 422
    assert client.delete(f"/api/v1/ontology/relationships/{rid}", headers=admin_headers).status_code == 204


def test_layout_saved(client, admin_headers):
    c = _concepts(client, admin_headers)["Invoice"]
    r = client.put("/api/v1/ontology/layout", headers=admin_headers,
                   json={"positions": [{"id": c["id"], "x": 11.5, "y": 22}]})
    assert r.status_code == 204
    c = _concepts(client, admin_headers)["Invoice"]
    assert (c["position_x"], c["position_y"]) == (11.5, 22)


def test_manager_read_only(client, manager_headers):
    c = _concepts(client, manager_headers)["Invoice"]
    assert client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=manager_headers,
                        json={"name": "X"}).status_code == 403
    assert client.post("/api/v1/ontology/concepts", headers=manager_headers, json={"name": "X"}).status_code == 403
    assert client.delete(f"/api/v1/ontology/concepts/{c['id']}", headers=manager_headers).status_code == 403


def test_ontology_is_tenant_scoped(client, admin_headers, other_headers):
    c = _concepts(client, admin_headers)["Invoice"]
    assert _ontology(client, other_headers)["concepts"] == []
    assert client.get(f"/api/v1/ontology/concepts/{c['id']}", headers=other_headers).status_code == 404
    assert client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=other_headers,
                        json={"name": "Hacked"}).status_code == 404


def test_cannot_remove_property_with_approved_mapping(client, admin_headers, fake_sources):
    from tests.conftest import approve_all, setup_all_sources
    setup_all_sources(client, admin_headers)
    approve_all(client, admin_headers)
    c = _concepts(client, admin_headers)["Invoice"]
    assert any(f["status"] == "approved" for f in c["mapped_fields"])
    props = [p for p in c["properties"] if p["name"] != "amount"]
    r = client.patch(f"/api/v1/ontology/concepts/{c['id']}", headers=admin_headers, json={"properties": props})
    assert r.status_code == 409 and "amount" in r.json()["error"]["message"]
