from app.core.logging import redact
from app.modules.audit.service import _scrub


def test_redacts_connection_string_password():
    assert "s3cret" not in redact("postgresql://user:s3cret@db:5432/x")


def test_redacts_key_value_secrets():
    out = redact('password=hunter2 api_key: abc123 Authorization: Bearer eyJhbGciOi.xyz')
    assert "hunter2" not in out and "abc123" not in out and "eyJhbGciOi" not in out


def test_audit_scrub_masks_sensitive_keys():
    assert _scrub({"password": "x", "nested": {"token": "y"}, "ok": 1}) == {"password": "***", "nested": {"token": "***"}, "ok": 1}
