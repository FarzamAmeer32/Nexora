from tests.agent_fixtures import QUESTION
from tests.test_agent import agent_sources, ready  # noqa: F401  (fixtures)

KEY = "high_value_unpaid"


def test_seeded_workflow_is_listed(client, manager_headers):
    wfs = client.get("/api/v1/workflows", headers=manager_headers).json()
    assert [w["key"] for w in wfs] == [KEY]
    assert wfs[0]["parameters"]["purchase_threshold"] == 100000 and wfs[0]["run_count"] == 0


def test_workflow_run_matches_the_chat_answer(client, admin_headers, ready):
    run = client.post(f"/api/v1/workflows/{KEY}/run", headers=admin_headers).json()
    assert run["trigger"] == "workflow" and run["question"] == QUESTION
    assert run["intent"]["plan_source"] == "workflow"
    assert [r["customer_id"] for r in run["result"]["data"]["rows"]] == ["C-1004", "C-1001", "C-1007"]
    wf = client.get(f"/api/v1/workflows/{KEY}", headers=admin_headers).json()
    assert wf["run_count"] == 1 and wf["last_run_status"] == "partial"
    runs = client.get(f"/api/v1/workflows/{KEY}/runs", headers=admin_headers).json()
    assert runs[0]["id"] == run["id"] and runs[0]["matched"] == 3


def test_threshold_is_configurable(client, admin_headers, manager_headers, ready):
    # One-off override by any user who may run workflows.
    run = client.post(f"/api/v1/workflows/{KEY}/run", json={"purchase_threshold": 150000},
                      headers=manager_headers).json()
    assert [r["customer_id"] for r in run["result"]["data"]["rows"]] == ["C-1004"]
    assert "Rs. 150,000" in run["question"]
    # Saved default: administrators only.
    r = client.patch(f"/api/v1/workflows/{KEY}", json={"parameters": {"purchase_threshold": 200000}},
                     headers=manager_headers)
    assert r.status_code == 403
    r = client.patch(f"/api/v1/workflows/{KEY}", json={"parameters": {"purchase_threshold": 200000}},
                     headers=admin_headers)
    assert r.status_code == 200 and r.json()["parameters"]["purchase_threshold"] == 200000
    run = client.post(f"/api/v1/workflows/{KEY}/run", headers=manager_headers).json()
    assert [r["customer_id"] for r in run["result"]["data"]["rows"]] == ["C-1004"]


def test_invalid_parameters_are_rejected(client, admin_headers):
    assert client.post(f"/api/v1/workflows/{KEY}/run", json={"purchase_threshold": -5},
                       headers=admin_headers).status_code == 422
    assert client.post(f"/api/v1/workflows/{KEY}/run", json={"sql": "drop table"},
                       headers=admin_headers).status_code == 422


def test_inactive_workflow_cannot_run(client, admin_headers):
    client.patch(f"/api/v1/workflows/{KEY}", json={"is_active": False}, headers=admin_headers)
    assert client.post(f"/api/v1/workflows/{KEY}/run", headers=admin_headers).status_code == 409


def test_workflows_are_tenant_scoped(client, other_headers):
    assert client.get("/api/v1/workflows", headers=other_headers).json() == []
    assert client.post(f"/api/v1/workflows/{KEY}/run", headers=other_headers).status_code == 404
