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
