"""Integration tests against the real demo sources started by docker compose.

Skipped unless RUN_INTEGRATION=1. Uses the CUSTOMERS_DB_*, ORDERS_MONGO_* and
INVOICE_API_* variables (point the hosts at localhost and the mapped ports).
"""
import os

import pytest

from app.integrations.base import ConnectorError
from app.integrations.mongodb import MongoAdapter
from app.integrations.postgres import PostgresAdapter
from app.integrations.rest_api import RestApiAdapter

pytestmark = pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1")

env = os.environ.get


def pg(password=None):
    return PostgresAdapter({"host": env("CUSTOMERS_DB_HOST", "localhost"), "port": int(env("CUSTOMERS_DB_PORT", "5433")),
                            "database": env("CUSTOMERS_DB_NAME", "crm"), "username": env("CUSTOMERS_DB_USER", "nexora_reader"),
                            "schema": env("CUSTOMERS_DB_SCHEMA", "crm"), "sslmode": "disable"},
                           {"password": password or env("CUSTOMERS_DB_PASSWORD")}, timeout=5)


def mongo(password=None):
    return MongoAdapter({"host": env("ORDERS_MONGO_HOST", "localhost"), "port": int(env("ORDERS_MONGO_PORT", "27017")),
                         "database": env("ORDERS_MONGO_DB", "sales"), "username": env("ORDERS_MONGO_USER", "nexora_reader"),
                         "auth_source": env("ORDERS_MONGO_DB", "sales")},
                        {"password": password or env("ORDERS_MONGO_PASSWORD")}, timeout=5)


def rest(key=None):
    return RestApiAdapter({"base_url": env("INVOICE_API_BASE_URL", "http://localhost:8081"), "auth_type": "api_key",
                           "endpoints": [{"name": "invoices", "path": "/api/invoices", "records_path": "data",
                                          "id_field": "invoiceNumber",
                                          "pagination": {"type": "page", "page_size": 5}}]},
                          {"api_key": key or env("INVOICE_API_KEY")}, timeout=5)


def test_postgres_connects_discovers_and_reads():
    assert pg().test_connection().ok
    ds = {d.name: d for d in pg().discover()}
    clients = ds["clients"]
    assert clients.key_fields == ["client_id"] and clients.record_count == 10
    fields = {f.name: f for f in clients.fields}
    assert fields["client_id"].required and not fields["email"].required and fields["created_at"].type == "datetime"
    rows = pg().fetch_records("clients", 100)
    assert len(rows) == 10 and rows[0]["client_id"].startswith("C-")


def test_postgres_invalid_credentials():
    with pytest.raises(ConnectorError) as e:
        pg("wrong-password").test_connection()
    assert e.value.kind == "auth"


def test_postgres_session_is_read_only():
    import psycopg
    a = pg()
    with a._connect() as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TABLE crm.should_fail (x int)")


def test_mongo_connects_discovers_and_reads():
    assert mongo().test_connection().ok
    ds = {d.name: d for d in mongo().discover()}
    fields = {f.name: f for f in ds["purchases"].fields}
    assert ds["purchases"].record_count == 15
    assert fields["order_no"].required and fields["client_ref"].required and fields["total_amount"].type == "integer"
    rows = mongo().fetch_records("purchases", 100)
    assert len(rows) == 15 and isinstance(rows[0]["_id"], str)


def test_mongo_invalid_credentials():
    with pytest.raises(ConnectorError) as e:
        mongo("wrong-password").test_connection()
    assert e.value.kind == "auth"


def test_rest_connects_paginates_and_reads():
    assert rest().test_connection().ok
    ds = rest().discover()[0]
    assert ds.record_count == 12
    assert len(rest().fetch_records("invoices", 100)) == 12


def test_rest_invalid_credentials():
    with pytest.raises(ConnectorError) as e:
        rest("wrong-key").test_connection()
    assert e.value.kind == "auth"
