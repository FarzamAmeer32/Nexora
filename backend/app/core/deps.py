"""Shared FastAPI dependencies: current user, org scoping, role checks."""
import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthError, ForbiddenError
from app.core.permissions import Permission, has_permission, permissions_for
from app.core.security import decode_access_token
from app.db.models import Role, User
from app.db.session import get_db

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    org_id: uuid.UUID
    role: Role
    email: str
    full_name: str
    session_id: uuid.UUID | None = None

    def can(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)

    @property
    def permissions(self) -> frozenset[Permission]:
        return permissions_for(self.role)


def user_from_token(db: Session, token: str) -> tuple[User, uuid.UUID]:
    """Validate an access token and its session; return the active user and the session id."""
    from app.modules.auth.service import session_is_active

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise AuthError("Your session has expired. Please sign in again.", code="token_expired")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid authentication token.", code="invalid_token")
    try:
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org"])
        session_id = uuid.UUID(payload["sid"])
    except (KeyError, ValueError, TypeError):
        raise AuthError("Invalid authentication token.", code="invalid_token")
    user = db.scalar(select(User).where(User.id == user_id, User.organization_id == org_id))
    if user is None or not user.is_active:
        raise AuthError("Account not found or disabled.", code="invalid_token")
    if not session_is_active(db, session_id, user.id):
        raise AuthError("This session was signed out. Please sign in again.", code="session_revoked")
    return user, session_id


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthError("Authentication required.")
    user, session_id = user_from_token(db, creds.credentials)
    return CurrentUser(id=user.id, org_id=user.organization_id, role=user.role, email=user.email,
                       full_name=user.full_name, session_id=session_id)


def require_permission(permission: Permission):
    """Route dependency: the signed-in user's role must grant `permission` (see app/core/permissions.py)."""
    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not user.can(permission):
            raise ForbiddenError("You do not have permission to perform this action.")
        return user

    _check.__permission__ = permission  # read by the route-coverage test
    return _check


def require_role(*roles: Role):
    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ForbiddenError("You do not have permission to perform this action.")
        return user

    return _check
