"""Shared FastAPI dependencies: current user, org scoping, role checks."""
from dataclasses import dataclass
import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AuthError, ForbiddenError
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


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise AuthError("Authentication required.")
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise AuthError("Your session has expired. Please sign in again.", code="token_expired")
    except jwt.InvalidTokenError:
        raise AuthError("Invalid authentication token.", code="invalid_token")

    try:
        user_id = uuid.UUID(payload["sub"])
        org_id = uuid.UUID(payload["org"])
    except (KeyError, ValueError):
        raise AuthError("Invalid authentication token.", code="invalid_token")

    user = db.scalar(select(User).where(User.id == user_id, User.organization_id == org_id))
    if user is None or not user.is_active:
        raise AuthError("Account not found or disabled.", code="invalid_token")
    return CurrentUser(id=user.id, org_id=user.organization_id, role=user.role, email=user.email, full_name=user.full_name)


def require_role(*roles: Role):
    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ForbiddenError("You do not have permission to perform this action.")
        return user

    return _check
