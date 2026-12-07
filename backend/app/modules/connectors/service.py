import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import ConnectorConfig, ConnectorStatus, Role
from app.modules.connectors.schemas import ConnectorAction, ConnectorOut

# Fields that may be shown to the UI. Anything else in settings is withheld.
_PUBLIC_SETTING_KEYS = {"host", "port", "database", "base_url", "auth_type", "endpoints", "collections", "schema"}


def public_settings(settings: dict) -> dict:
    return {k: v for k, v in (settings or {}).items() if k in _PUBLIC_SETTING_KEYS}


def actions_for(connector: ConnectorConfig, role: Role) -> list[ConnectorAction]:
    is_admin = role == Role.admin
    configured = connector.status != ConnectorStatus.not_configured
    return [
        ConnectorAction(
            key="configure",
            label="Configure",
            enabled=False,
            reason="Connection setup arrives in v0.2." if is_admin else "Only administrators can configure connectors.",
        ),
        ConnectorAction(
            key="test",
            label="Test connection",
            enabled=False,
            reason="Configure the connector first (available in v0.2)." if not configured else "Available in v0.2.",
        ),
    ]


def to_out(connector: ConnectorConfig, role: Role) -> ConnectorOut:
    out = ConnectorOut.model_validate(connector)
    out.settings = public_settings(connector.settings)
    out.actions = actions_for(connector, role)
    return out


def list_connectors(db: Session, org_id: uuid.UUID) -> list[ConnectorConfig]:
    return list(
        db.scalars(
            select(ConnectorConfig).where(ConnectorConfig.organization_id == org_id).order_by(ConnectorConfig.created_at)
        ).all()
    )


def get_connector(db: Session, org_id: uuid.UUID, connector_id: uuid.UUID) -> ConnectorConfig:
    connector = db.scalar(
        select(ConnectorConfig).where(ConnectorConfig.id == connector_id, ConnectorConfig.organization_id == org_id)
    )
    if connector is None:
        raise NotFoundError("Connector not found.")
    return connector
