"""Sign-in sessions: creation, refresh-token rotation, revocation and lockout."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthError
from app.core.security import create_access_token, hash_token, new_refresh_token
from app.db.base import utcnow
from app.db.models import AuthSession, User
from app.modules.audit.service import record_event


def aware(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _client(request: Request | None) -> tuple[str, str]:
    if request is None:
        return "", ""
    ua = (request.headers.get("user-agent") or "")[:300]
    ip = request.client.host if request.client else ""
    return ua, ip[:64]


def set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.refresh_cookie_name, token, max_age=s.refresh_token_expire_days * 86400, httponly=True,
        secure=s.secure_cookies, samesite="strict", path="/api/v1/auth",
    )


def clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.refresh_cookie_name, path="/api/v1/auth", httponly=True,
                           secure=s.secure_cookies, samesite="strict")


def check_lockout(user: User) -> None:
    locked = aware(user.locked_until)
    if locked and locked > datetime.now(UTC):
        minutes = max(1, int((locked - datetime.now(UTC)).total_seconds() // 60) + 1)
        raise AuthError(f"Too many failed sign-ins. Try again in {minutes} minute(s).", code="account_locked")


def register_failure(db: Session, user: User) -> None:
    s = get_settings()
    user.failed_login_count = (user.failed_login_count or 0) + 1
    if user.failed_login_count >= s.login_max_failures:
        user.locked_until = utcnow() + timedelta(minutes=s.login_lockout_minutes)
        user.failed_login_count = 0
        record_event(db, org_id=user.organization_id, actor_user_id=user.id, actor_label=user.email,
                     action="auth.lockout", status="failure",
                     details={"minutes": s.login_lockout_minutes})
    db.commit()


def start_session(db: Session, user: User, request: Request | None) -> tuple[str, int, str, AuthSession]:
    s = get_settings()
    refresh = new_refresh_token()
    ua, ip = _client(request)
    sess = AuthSession(organization_id=user.organization_id, user_id=user.id, refresh_token_hash=hash_token(refresh),
                       user_agent=ua, ip_address=ip,
                       expires_at=utcnow() + timedelta(days=s.refresh_token_expire_days))
    db.add(sess)
    db.flush()
    access, expires_in = create_access_token(user_id=user.id, org_id=user.organization_id, role=user.role.value,
                                             session_id=sess.id)
    return access, expires_in, refresh, sess


def revoke(db: Session, sess: AuthSession, reason: str) -> None:
    if sess.revoked_at is None:
        sess.revoked_at = utcnow()
        sess.revoked_reason = reason


def refresh_session(db: Session, token: str | None, request: Request | None) -> tuple[str, int, str, User]:
    if not token:
        raise AuthError("Your session has ended. Please sign in again.", code="session_ended")
    h = hash_token(token)
    sess = db.scalar(select(AuthSession).where(AuthSession.refresh_token_hash == h))
    if sess is None:
        # An already-rotated token presented again means it was copied: end that session.
        stolen = db.scalar(select(AuthSession).where(AuthSession.previous_token_hash == h))
        if stolen is not None and stolen.revoked_at is None:
            revoke(db, stolen, "refresh_token_reuse")
            user = db.get(User, stolen.user_id)
            record_event(db, org_id=stolen.organization_id, actor_user_id=stolen.user_id,
                         actor_label=user.email if user else "unknown", action="auth.session_revoked",
                         status="failure", target_type="session", target_id=str(stolen.id),
                         details={"reason": "refresh_token_reuse"})
            db.commit()
        raise AuthError("Your session has ended. Please sign in again.", code="session_ended")
    if sess.revoked_at is not None or aware(sess.expires_at) <= datetime.now(UTC):
        raise AuthError("Your session has ended. Please sign in again.", code="session_ended")
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        revoke(db, sess, "user_disabled")
        db.commit()
        raise AuthError("Account not found or disabled.", code="session_ended")
    new = new_refresh_token()
    sess.previous_token_hash = h
    sess.refresh_token_hash = hash_token(new)
    sess.last_used_at = utcnow()
    ua, ip = _client(request)
    if ip:
        sess.ip_address = ip
    access, expires_in = create_access_token(user_id=user.id, org_id=user.organization_id, role=user.role.value,
                                             session_id=sess.id)
    db.commit()
    return access, expires_in, new, user


def session_is_active(db: Session, session_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    sess = db.get(AuthSession, session_id)
    return (sess is not None and sess.user_id == user_id and sess.revoked_at is None
            and aware(sess.expires_at) > datetime.now(UTC))


def revoke_all_for_user(db: Session, user_id: uuid.UUID, reason: str, *, except_id: uuid.UUID | None = None) -> int:
    q = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if except_id is not None:
        q = q.where(AuthSession.id != except_id)
    res = db.execute(q.values(revoked_at=utcnow(), revoked_reason=reason))
    return res.rowcount or 0
