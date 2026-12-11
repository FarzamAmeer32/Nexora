import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import CurrentUser, get_current_user, require_permission
from app.core.errors import AuthError, NotFoundError
from app.core.permissions import P
from app.core.security import verify_password
from app.db.base import utcnow
from app.db.models import AuthSession, User
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.auth import service
from app.modules.auth.schemas import LoginRequest, SessionOut, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = "Incorrect email or password."


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is not None:
        service.check_lockout(user)
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        if user is not None:
            record_event(db, org_id=user.organization_id, actor_user_id=user.id, actor_label=user.email,
                         action="auth.login", status="failure", details={"reason": "invalid_credentials"})
            service.register_failure(db, user)
        raise AuthError(INVALID, code="invalid_credentials")

    user.last_login_at = utcnow()
    user.failed_login_count = 0
    user.locked_until = None
    access, expires_in, refresh, sess = service.start_session(db, user, request)
    record_event(db, org_id=user.organization_id, actor_user_id=user.id, actor_label=user.email, action="auth.login",
                 target_type="session", target_id=str(sess.id))
    service.set_refresh_cookie(response, refresh)
    return TokenResponse(access_token=access, expires_in=expires_in)


@router.post("/refresh", response_model=TokenResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """Swap the refresh cookie for a new access token. The refresh token rotates on every call."""
    token = request.cookies.get(get_settings().refresh_cookie_name)
    try:
        access, expires_in, new_refresh, _ = service.refresh_session(db, token, request)
    except AuthError:
        service.clear_refresh_cookie(response)
        raise
    service.set_refresh_cookie(response, new_refresh)
    return TokenResponse(access_token=access, expires_in=expires_in)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """End this session on the server: its access and refresh tokens stop working at once."""
    if user.session_id is not None:
        sess = db.get(AuthSession, user.session_id)
        if sess is not None:
            service.revoke(db, sess, "logout")
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="auth.logout",
                 target_type="session", target_id=str(user.session_id))
    service.clear_refresh_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    out = UserOut.model_validate(db.get(User, user.id))
    out.permissions = sorted(p.value for p in user.permissions)
    return out


@router.get("/sessions", response_model=list[SessionOut])
def sessions(user: CurrentUser = Depends(require_permission(P.sessions_own)), db: Session = Depends(get_db)):
    now = datetime.now(UTC)
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
                      .order_by(AuthSession.last_used_at.desc())).all()
    out = []
    for s in rows:
        if service.aware(s.expires_at) <= now:
            continue
        item = SessionOut.model_validate(s)
        item.current = s.id == user.session_id
        out.append(item)
    return out


@router.post("/sessions/{session_id}/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(session_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.sessions_own)),
                   db: Session = Depends(get_db)):
    sess = db.get(AuthSession, session_id)
    if sess is None or sess.user_id != user.id:
        raise NotFoundError("Session not found.")
    service.revoke(db, sess, "user_revoked")
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email,
                 action="auth.session_revoked", target_type="session", target_id=str(session_id),
                 details={"reason": "user_revoked"})


@router.post("/sessions/revoke-others", status_code=status.HTTP_204_NO_CONTENT)
def revoke_other_sessions(user: CurrentUser = Depends(require_permission(P.sessions_own)),
                          db: Session = Depends(get_db)):
    count = service.revoke_all_for_user(db, user.id, "user_revoked_others", except_id=user.session_id)
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email,
                 action="auth.session_revoked", details={"reason": "user_revoked_others", "count": count})
