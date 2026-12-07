from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter(prefix="/health", tags=["health"])


class HealthOut(BaseModel):
    status: str
    service: str
    version: str
    environment: str


class ReadyOut(BaseModel):
    status: str
    checks: dict[str, str]


@router.get("", response_model=HealthOut)
def health():
    s = get_settings()
    return HealthOut(status="ok", service="nexora-backend", version=s.app_version, environment=s.app_env)


@router.get("/ready", response_model=ReadyOut, responses={503: {"model": ReadyOut}})
def ready(db: Session = Depends(get_db)):
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    body = ReadyOut(status="ok" if ok else "degraded", checks=checks)
    return body if ok else JSONResponse(status_code=503, content=body.model_dump())
