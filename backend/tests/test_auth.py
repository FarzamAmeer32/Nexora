import jwt

from tests.conftest import ADMIN, login


def test_login_success_and_me(client, admin_headers):
    r = client.get("/api/v1/auth/me", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == ADMIN[0]
    assert body["role"] == "admin"
    assert "password_hash" not in body


def test_login_wrong_password(client):
    r = client.post("/api/v1/auth/login", json={"email": ADMIN[0], "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_credentials"


def test_login_unknown_user_same_message(client):
    r = client.post("/api/v1/auth/login", json={"email": "nobody@nexora.local", "password": "x"})
    assert r.status_code == 401
    assert r.json()["error"]["message"] == "Incorrect email or password."


def test_protected_endpoint_requires_token(client):
    assert client.get("/api/v1/org").status_code == 401


def test_tampered_token_rejected(client):
    forged = jwt.encode({"sub": "x", "org": "y", "role": "admin"}, "wrong-secret", algorithm="HS256")
    r = client.get("/api/v1/org", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_expired_token_rejected(client, monkeypatch):
    from app.core import config

    monkeypatch.setattr(config.get_settings(), "access_token_expire_minutes", -1)
    r = client.post("/api/v1/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]})
    token = r.json()["access_token"]
    r = client.get("/api/v1/org", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "token_expired"


def test_logout_revokes_session_and_records_audit(client, admin_headers):
    assert client.post("/api/v1/auth/logout", headers=admin_headers).status_code == 204
    # The token stops working at once, before it expires.
    r = client.get("/api/v1/org", headers=admin_headers)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "session_revoked"
    fresh = login(client, ADMIN)
    actions = [e["action"] for e in client.get("/api/v1/audit", headers=fresh).json()["items"]]
    assert "auth.logout" in actions
