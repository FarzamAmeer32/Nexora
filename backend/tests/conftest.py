"""Test setup. Uses TEST_DATABASE_URL (Postgres recommended) or a local SQLite file."""
import os
from pathlib import Path

_db_file = Path(__file__).parent / ".test.db"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{_db_file}")
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-use-0123456789"
os.environ.setdefault("SEED_ADMIN_PASSWORD", "AdminPass!123")
os.environ.setdefault("SEED_MANAGER_PASSWORD", "ManagerPass!123")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import ConnectorConfig, ConnectorType, Organization, Role, User  # noqa: E402
from app.db.session import get_engine, get_sessionmaker  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed import seed  # noqa: E402

ADMIN = ("admin@nexora.local", os.environ["SEED_ADMIN_PASSWORD"])
MANAGER = ("manager@nexora.local", os.environ["SEED_MANAGER_PASSWORD"])
OTHER = ("someone@other.local", "OtherPass!123")


@pytest.fixture(autouse=True)
def fresh_db():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed()
    # A second organization, used to prove tenant scoping.
    db = get_sessionmaker()()
    other = Organization(name="Other Org", slug="other-org", workspace_code="OTHER-001", settings={})
    db.add(other)
    db.flush()
    db.add(User(organization_id=other.id, email=OTHER[0], full_name="Other User", role=Role.admin,
                password_hash=hash_password(OTHER[1])))
    db.add(ConnectorConfig(organization_id=other.id, name="Other secret DB", type=ConnectorType.postgres,
                           description="belongs to another tenant", settings={"host": "other", "password": "x"}))
    db.commit()
    db.close()
    yield


@pytest.fixture
def client():
    return TestClient(app)


def login(client, creds) -> dict:
    r = client.post("/api/v1/auth/login", json={"email": creds[0], "password": creds[1]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin_headers(client):
    return login(client, ADMIN)


@pytest.fixture
def manager_headers(client):
    return login(client, MANAGER)


@pytest.fixture
def other_headers(client):
    return login(client, OTHER)


# ---------------------------------------------------------------------------
# Fake source systems for pipeline tests. They implement the adapter contract
# with in-memory data shaped like the demo sources (different field names per
# system, one bad record each), so the whole pipeline runs without servers.
# The real adapters are tested separately in test_adapter_*.py.
# ---------------------------------------------------------------------------
from app.db.models import ConnectorType as _CT  # noqa: E402
from app.integrations import registry  # noqa: E402
from app.integrations.base import ConnectorError, DatasetInfo, FieldInfo, TestResult, infer_fields  # noqa: E402

FAKE_DATA = {
    _CT.postgres: ("clients", "table", ["client_id"], [
        {"client_id": "C-1001", "full_name": "Hamza Qureshi", "company_name": "Qureshi Traders", "city": "Lahore"},
        {"client_id": "C-1002", "full_name": "Sana Malik", "company_name": "Malik Textiles", "city": "Faisalabad"},
        {"client_id": "C-1003", "full_name": None, "company_name": None, "city": "Multan"},
    ]),
    _CT.mongodb: ("purchases", "collection", ["_id"], [
        {"_id": "a1", "order_no": "PO-1", "client_ref": "C-1001", "total_amount": 60000, "order_date": "2026-01-10T00:00:00"},
        {"_id": "a2", "order_no": "PO-2", "client_ref": "c-1001 ", "total_amount": 55000.5, "order_date": "2026-02-14T00:00:00"},
        {"_id": "a3", "order_no": "PO-3", "client_ref": "C-1002", "total_amount": "pending", "order_date": "2026-03-01T00:00:00"},
    ]),
    _CT.rest_api: ("invoices", "endpoint", ["invoiceNumber"], [
        {"invoiceNumber": "INV-1", "accountHolderId": "C-1001", "amountDue": 55000, "status": "unpaid", "dueDate": "2026-03-18"},
        {"invoiceNumber": "INV-2", "accountHolderId": "C-1002", "amountDue": 150000, "status": "paid", "dueDate": "2026-02-23"},
    ]),
}


class FakeAdapter:
    fail_with: ConnectorError | None = None

    def __init__(self, connector):
        self.ctype = connector.type

    def _check(self):
        if FakeAdapter.fail_with:
            raise FakeAdapter.fail_with

    def test_connection(self):
        self._check()
        return TestResult(ok=True, message="Connected to fake source.", latency_ms=1)

    def discover(self):
        self._check()
        name, kind, keys, rows = FAKE_DATA[self.ctype]
        if self.ctype == _CT.postgres:
            fields = [FieldInfo("client_id", "string", True, False), FieldInfo("full_name", "string", True, False),
                      FieldInfo("company_name", "string"), FieldInfo("city", "string")]
        else:
            fields = infer_fields(rows, require_threshold=0.9)
        return [DatasetInfo(name=name, kind=kind, fields=fields, key_fields=keys, record_count=len(rows))]

    def fetch_records(self, dataset, limit):
        self._check()
        return [dict(r) for r in FAKE_DATA[self.ctype][3][:limit]]


@pytest.fixture
def fake_sources(monkeypatch):
    FakeAdapter.fail_with = None
    monkeypatch.setattr(registry, "adapter_factory", FakeAdapter)
    yield FakeAdapter
    FakeAdapter.fail_with = None


CONFIGS = {
    "postgres": {"type": "postgres", "settings": {"host": "customers-db", "port": 5432, "database": "crm",
                                                   "username": "nexora_reader", "schema": "crm"},
                 "secrets": {"password": "pg-secret-value"}},
    "mongodb": {"type": "mongodb", "settings": {"host": "orders-db", "database": "sales", "username": "reader"},
                "secrets": {"password": "mongo-secret-value"}},
    "rest_api": {"type": "rest_api", "settings": {"base_url": "http://invoice-api:8000", "auth_type": "api_key",
                                                   "endpoints": [{"name": "invoices", "path": "/api/invoices",
                                                                  "records_path": "data", "id_field": "invoiceNumber"}]},
                 "secrets": {"api_key": "rest-secret-value"}},
}


def connectors_by_type(client, headers) -> dict:
    return {c["type"]: c for c in client.get("/api/v1/connectors", headers=headers).json()}


def setup_all_sources(client, headers) -> dict:
    """Configure, test, discover and sync all three connectors. Returns connectors by type."""
    by_type = connectors_by_type(client, headers)
    for t, c in by_type.items():
        assert client.put(f"/api/v1/connectors/{c['id']}/config", json=CONFIGS[t], headers=headers).status_code == 200
        assert client.post(f"/api/v1/connectors/{c['id']}/test", headers=headers).json()["ok"] is True
        assert client.post(f"/api/v1/connectors/{c['id']}/discover", headers=headers).status_code == 200
        assert client.post(f"/api/v1/connectors/{c['id']}/sync", headers=headers).status_code == 200
    return by_type


def approve_all(client, headers) -> None:
    for m in client.get("/api/v1/mappings?status=suggested", headers=headers).json():
        r = client.post(f"/api/v1/mappings/{m['id']}/approve", json={}, headers=headers)
        assert r.status_code == 200, r.text
