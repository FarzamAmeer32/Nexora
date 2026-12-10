"""The business question end to end against the real demo sources (PostgreSQL, MongoDB, REST API).

Skipped unless RUN_INTEGRATION=1; uses the same environment variables as test_integration_sources.py.
"""
import os

import pytest

from tests.agent_fixtures import QUESTION
from tests.conftest import approve_all, connectors_by_type

pytestmark = pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1")
env = os.environ.get


def real_configs() -> dict:
    return {
        "postgres": {"type": "postgres", "settings": {
            "host": env("CUSTOMERS_DB_HOST", "localhost"), "port": int(env("CUSTOMERS_DB_PORT", "5433")),
            "database": env("CUSTOMERS_DB_NAME", "crm"), "username": env("CUSTOMERS_DB_USER", "nexora_reader"),
            "schema": env("CUSTOMERS_DB_SCHEMA", "crm"), "sslmode": "disable"},
            "secrets": {"password": env("CUSTOMERS_DB_PASSWORD")}},
        "mongodb": {"type": "mongodb", "settings": {
            "host": env("ORDERS_MONGO_HOST", "localhost"), "port": int(env("ORDERS_MONGO_PORT", "27017")),
            "database": env("ORDERS_MONGO_DB", "sales"), "username": env("ORDERS_MONGO_USER", "nexora_reader"),
            "auth_source": env("ORDERS_MONGO_DB", "sales")},
            "secrets": {"password": env("ORDERS_MONGO_PASSWORD")}},
        "rest_api": {"type": "rest_api", "settings": {
            "base_url": env("INVOICE_API_BASE_URL", "http://localhost:8081"), "auth_type": "api_key",
            "endpoints": [{"name": "invoices", "path": "/api/invoices", "records_path": "data", "id_field": "invoiceNumber",
                           "pagination": {"type": "page", "page_size": 5, "total_pages_path": "total_pages"}}]},
            "secrets": {"api_key": env("INVOICE_API_KEY")}},
    }


def test_business_question_on_real_sources(client, admin_headers):
    cfg = real_configs()
    for t, c in connectors_by_type(client, admin_headers).items():
        assert client.put(f"/api/v1/connectors/{c['id']}/config", json=cfg[t], headers=admin_headers).status_code == 200
        assert client.post(f"/api/v1/connectors/{c['id']}/test", headers=admin_headers).json()["ok"] is True
        assert client.post(f"/api/v1/connectors/{c['id']}/discover", headers=admin_headers).status_code == 200
    approve_all(client, admin_headers)
    run = client.post("/api/v1/agent/chat", json={"question": QUESTION}, headers=admin_headers).json()["run"]
    data = run["result"]["data"]
    assert [r["customer_id"] for r in data["rows"]] == ["C-1004", "C-1001", "C-1010", "C-1007"]
    assert {r["customer_id"]: r["total_purchases"] for r in data["rows"]} == {
        "C-1004": 210000, "C-1001": 115000, "C-1010": 115000, "C-1007": 101000}
    assert sorted(n["customer_id"] for n in data["needs_review"]) == ["C-1002", "C-1005"]
    assert {s["connector_type"] for s in run["sources"]} == {"postgres", "mongodb", "rest_api"}
