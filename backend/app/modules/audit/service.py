import uuid

from sqlalchemy.orm import Session

from app.core.logging import redact
from app.db.models import AuditEvent

_SENSITIVE_KEYS = {"password", "secret", "token", "api_key", "apikey", "authorization", "connection_string"}


def _scrub(details: dict) -> dict:
    clean: dict = {}
    for key, value in details.items():
        if key.lower() in _SENSITIVE_KEYS:
            clean[key] = "***"
        elif isinstance(value, dict):
            clean[key] = _scrub(value)
        elif isinstance(value, str):
            clean[key] = redact(value)
        else:
            clean[key] = value
    return clean


def record_event(
    db: Session,
    *,
    org_id: uuid.UUID,
    action: str,
    actor_label: str,
    actor_user_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    status: str = "success",
    details: dict | None = None,
    run_id: str | None = None,
    tool_name: str | None = None,
    duration_ms: int | None = None,
    commit: bool = True,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=org_id,
        actor_user_id=actor_user_id,
        actor_label=actor_label,
        action=action,
        target_type=target_type,
        target_id=target_id,
        status=status,
        details=_scrub(details or {}),
        run_id=run_id,
        tool_name=tool_name,
        duration_ms=duration_ms,
    )
    db.add(event)
    if commit:
        db.commit()
    return event
