import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user
from app.db.models import ConnectorStatus
from app.db.session import get_db
from app.modules.connectors import service
from app.modules.connectors.schemas import ConnectorOut, ConnectorStatusOut

router = APIRouter(prefix="/connectors", tags=["connectors"])


@router.get("", response_model=list[ConnectorOut])
def list_connectors(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return [service.to_out(c, user.role) for c in service.list_connectors(db, user.org_id)]


@router.get("/{connector_id}", response_model=ConnectorOut)
def get_connector(connector_id: uuid.UUID, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.to_out(service.get_connector(db, user.org_id, connector_id), user.role)


@router.get("/{connector_id}/status", response_model=ConnectorStatusOut)
def connector_status(connector_id: uuid.UUID, user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    c = service.get_connector(db, user.org_id, connector_id)
    return ConnectorStatusOut(
        id=c.id, status=c.status, status_message=c.status_message, last_tested_at=c.last_tested_at,
        last_synced_at=c.last_synced_at, healthy=c.status == ConnectorStatus.connected,
    )
