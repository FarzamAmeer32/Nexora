from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user
from app.core.errors import AuthError
from app.core.security import create_access_token, verify_password
from app.db.base import utcnow
from app.db.models import User
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.auth.schemas import LoginRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        if user is not None:
            record_event(db, org_id=user.organization_id, actor_user_id=user.id, actor_label=user.email,
                         action="auth.login", status="failure", details={"reason": "invalid_credentials"})
        raise AuthError("Incorrect email or password.", code="invalid_credentials")

    user.last_login_at = utcnow()
    token, expires_in = create_access_token(user_id=user.id, org_id=user.organization_id, role=user.role.value)
    record_event(db, org_id=user.organization_id, actor_user_id=user.id, actor_label=user.email, action="auth.login")
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    # Tokens are stateless; the client discards its token. Server-side revocation arrives in v1.0.
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="auth.logout")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.get(User, user.id)
