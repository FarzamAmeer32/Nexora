import uuid

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.db.models import ConnectorStatus
from app.db.session import get_db
from app.modules.connectors import service
from app.modules.connectors.schemas import (
    ConnectorConfigBody, ConnectorOut, ConnectorStatusOut, DiscoverOut, PreviewOut, SyncOut, TestOut,
)
from app.modules.schema_registry.service import record_stats

router = APIRouter(prefix="/connectors", tags=["connectors"])

@router.get("", response_model=list[ConnectorOut])
def list_connectors(user: CurrentUser = Depends(require_permission(P.connectors_read)), db: Session = Depends(get_db)):
    stats = record_stats(db, user.org_id)
    return [service.to_out(db, c, user.role, stats) for c in service.list_connectors(db, user.org_id)]


@router.get("/{connector_id}", response_model=ConnectorOut)
def get_connector(connector_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.connectors_read)), db: Session = Depends(get_db)):
    return service.to_out(db, service.get_connector(db, user.org_id, connector_id), user.role)


@router.get("/{connector_id}/status", response_model=ConnectorStatusOut)
def connector_status(connector_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.connectors_read)), db: Session = Depends(get_db)):
    c = service.get_connector(db, user.org_id, connector_id)
    return ConnectorStatusOut(
        id=c.id, status=c.status, status_message=c.status_message, last_tested_at=c.last_tested_at,
        last_synced_at=c.last_synced_at, healthy=c.status == ConnectorStatus.connected,
    )


@router.put("/{connector_id}/config", response_model=ConnectorOut)
def configure(connector_id: uuid.UUID, body: ConnectorConfigBody = Body(...), user: CurrentUser = Depends(require_permission(P.connectors_manage)),
              db: Session = Depends(get_db)):
    c = service.get_connector(db, user.org_id, connector_id)
    service.configure(db, c, body, user.id, user.email)
    return service.to_out(db, c, user.role)


@router.post("/{connector_id}/test", response_model=TestOut)
def test_connection(connector_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.connectors_manage)), db: Session = Depends(get_db)):
    return service.test(db, service.get_connector(db, user.org_id, connector_id), user.id, user.email)


@router.post("/{connector_id}/discover", response_model=DiscoverOut)
def discover(connector_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.connectors_manage)), db: Session = Depends(get_db)):
    return service.discover(db, service.get_connector(db, user.org_id, connector_id), user.id, user.email)


@router.post("/{connector_id}/sync", response_model=SyncOut)
def sync(connector_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.connectors_manage)), db: Session = Depends(get_db)):
    return service.sync(db, service.get_connector(db, user.org_id, connector_id), user.id, user.email)


@router.get("/{connector_id}/datasets/{dataset}/preview", response_model=PreviewOut)
def preview(connector_id: uuid.UUID, dataset: str, limit: int = Query(20, ge=1, le=100),
            user: CurrentUser = Depends(require_permission(P.connectors_manage)), db: Session = Depends(get_db)):
    return service.preview(db, service.get_connector(db, user.org_id, connector_id), dataset, limit)
