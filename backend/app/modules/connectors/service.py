"""Connector configuration and the read-only pipeline: test, discover, sync, preview."""
from __future__ import annotations

import logging
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secrets, encrypt_secrets
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.permissions import P, has_permission
from app.db.base import utcnow
from app.db.models import ConnectorConfig, ConnectorStatus, MappingStatus, Role, SemanticMapping, SourceSchema
from app.integrations.base import ConnectorError
from app.integrations.policy import check_connection_policy
from app.integrations.registry import get_adapter
from app.modules.audit.service import record_event
from app.modules.connectors.schemas import (
    ConnectorAction, ConnectorOut, ConnectorStats, DiscoveredDataset, DiscoverOut, PreviewOut, SyncOut, TestOut,
)

log = logging.getLogger("nexora.connectors")

# Fields that may be shown to the UI. Anything else in settings is withheld.
_PUBLIC_SETTING_KEYS = {
    "host", "port", "database", "schema", "username", "sslmode", "auth_source", "tls", "timeout_seconds",
    "base_url", "auth_type", "api_key_header", "health_path", "endpoints",
}


def public_settings(settings: dict) -> dict:
    return {k: v for k, v in (settings or {}).items() if k in _PUBLIC_SETTING_KEYS}


def _has_schemas(db: Session, connector: ConnectorConfig) -> bool:
    return db.scalar(select(SourceSchema.id).where(SourceSchema.connector_id == connector.id,
                                                   SourceSchema.is_active.is_(True)).limit(1)) is not None


def actions_for(connector: ConnectorConfig, role: Role, has_schemas: bool) -> list[ConnectorAction]:
    if not has_permission(role, P.connectors_manage):
        reason = "Only administrators can manage connectors."
        return [ConnectorAction(key=k, label=label, enabled=False, reason=reason) for k, label in
                (("configure", "Configure"), ("test", "Test connection"), ("discover", "Discover schema"),
                 ("sync", "Sync records"))]
    configured = connector.status != ConnectorStatus.not_configured
    need_config = None if configured else "Configure the connection first."
    return [
        ConnectorAction(key="configure", label="Configure" if not configured else "Edit settings", enabled=True),
        ConnectorAction(key="test", label="Test connection", enabled=configured, reason=need_config),
        ConnectorAction(key="discover", label="Discover schema", enabled=configured, reason=need_config),
        ConnectorAction(key="sync", label="Sync records", enabled=configured and has_schemas,
                        reason=need_config or (None if has_schemas else "Discover the schema first.")),
    ]


def stats_for(db: Session, connector: ConnectorConfig, record_stats: dict) -> ConnectorStats:
    datasets = [k for k in record_stats if k[0] == connector.id]
    s = ConnectorStats(
        datasets=len(db.scalars(select(SourceSchema.id).where(SourceSchema.connector_id == connector.id,
                                                              SourceSchema.is_active.is_(True))).all()),
        records=sum(record_stats[k]["total"] for k in datasets),
        valid_records=sum(record_stats[k]["valid"] for k in datasets),
        invalid_records=sum(record_stats[k]["invalid"] for k in datasets),
    )
    for status in db.scalars(select(SemanticMapping.status).where(SemanticMapping.connector_id == connector.id)).all():
        if status == MappingStatus.approved:
            s.approved_mappings += 1
        elif status == MappingStatus.suggested:
            s.pending_mappings += 1
    return s


def to_out(db: Session, connector: ConnectorConfig, role: Role, record_stats: dict | None = None) -> ConnectorOut:
    from app.modules.schema_registry.service import record_stats as _rs

    out = ConnectorOut.model_validate(connector)
    out.settings = public_settings(connector.settings)
    try:
        out.secrets_set = sorted(decrypt_secrets(connector.encrypted_secret)) if has_permission(role, P.connectors_secrets_read) else []
    except AppError:
        out.secrets_set = []
    out.actions = actions_for(connector, role, _has_schemas(db, connector))
    out.stats = stats_for(db, connector, record_stats if record_stats is not None else _rs(db, connector.organization_id))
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


# -- Configuration -------------------------------------------------------------------

def apply_config(connector: ConnectorConfig, settings: dict, secrets: dict[str, str | None]) -> list[str]:
    """Store settings and merge secrets (None keeps, "" clears). Returns the names of changed fields."""
    changed = [k for k in set(settings) | set(connector.settings or {})
               if (connector.settings or {}).get(k) != settings.get(k)]
    current = decrypt_secrets(connector.encrypted_secret) if connector.encrypted_secret else {}
    for key, value in secrets.items():
        if value is None:
            continue
        if value == "":
            current.pop(key, None)
        else:
            current[key] = value
        changed.append(key)
    connector.settings = settings
    connector.encrypted_secret = encrypt_secrets(current)
    connector.status = ConnectorStatus.untested
    connector.status_message = "Settings saved. Run Test connection to check them."
    return sorted(set(changed))


def configure(db: Session, connector: ConnectorConfig, body, actor_id: uuid.UUID, actor: str) -> list[str]:
    if body.type != connector.type.value:
        raise AppError(f"This connector is a {connector.type.value} connector.", code="type_mismatch", status_code=422)
    settings = body.settings.model_dump(by_alias=True, mode="json")
    try:
        check_connection_policy(connector.type, settings)
    except ConnectorError as exc:
        record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor,
                     action="connector.configure", target_type="connector", target_id=str(connector.id),
                     status="failure", details={"name": connector.name, "error": exc.message, "kind": exc.kind})
        raise AppError(exc.message, code="connector_policy", status_code=422) from None
    changed = apply_config(connector, settings, body.secrets.model_dump())
    record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor,
                 action="connector.configure", target_type="connector", target_id=str(connector.id),
                 details={"name": connector.name, "fields": changed}, commit=False)
    db.commit()
    return changed


def _require_configured(connector: ConnectorConfig) -> None:
    if connector.status == ConnectorStatus.not_configured:
        raise ConflictError("Configure this connector before using it.")


def _fail(db: Session, connector: ConnectorConfig, actor_id, actor: str, action: str, exc: ConnectorError,
          started: float) -> None:
    connector.status = ConnectorStatus.failed
    connector.status_message = exc.message
    connector.last_tested_at = utcnow()
    record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor, action=action,
                 target_type="connector", target_id=str(connector.id), status="failure",
                 duration_ms=int((time.perf_counter() - started) * 1000),
                 details={"name": connector.name, "error": exc.message, "kind": exc.kind}, commit=False)
    db.commit()


def test(db: Session, connector: ConnectorConfig, actor_id: uuid.UUID, actor: str) -> TestOut:
    _require_configured(connector)
    started = time.perf_counter()
    try:
        result = get_adapter(connector).test_connection()
    except ConnectorError as exc:
        _fail(db, connector, actor_id, actor, "connector.test", exc, started)
        return TestOut(ok=False, status=connector.status, message=exc.message, latency_ms=None,
                       details={"kind": exc.kind}, tested_at=connector.last_tested_at)
    connector.status = ConnectorStatus.connected
    connector.status_message = result.message
    connector.last_tested_at = utcnow()
    record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor,
                 action="connector.test", target_type="connector", target_id=str(connector.id),
                 duration_ms=result.latency_ms, details={"name": connector.name, "message": result.message},
                 commit=False)
    db.commit()
    return TestOut(ok=True, status=connector.status, message=result.message, latency_ms=result.latency_ms,
                   details=result.details, tested_at=connector.last_tested_at)


def discover(db: Session, connector: ConnectorConfig, actor_id: uuid.UUID, actor: str) -> DiscoverOut:
    from app.modules.schema_registry.service import register_discovered
    from app.modules.semantic.service import suggest_for_schemas

    _require_configured(connector)
    started = time.perf_counter()
    try:
        datasets = get_adapter(connector).discover()
    except ConnectorError as exc:
        _fail(db, connector, actor_id, actor, "connector.discover", exc, started)
        raise AppError(exc.message, code=f"connector_{exc.kind}", status_code=502) from None
    results = register_discovered(db, connector, datasets, actor)
    created = suggest_for_schemas(db, connector.organization_id, [r.schema for r in results])
    connector.status = ConnectorStatus.connected
    connector.status_message = f"Discovered {len(results)} dataset(s)."
    record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor,
                 action="connector.discover", target_type="connector", target_id=str(connector.id),
                 duration_ms=int((time.perf_counter() - started) * 1000),
                 details={"name": connector.name, "datasets": [f"{r.schema.dataset}@v{r.schema.version}" for r in results],
                          "suggestions_created": created}, commit=False)
    db.commit()
    return DiscoverOut(
        datasets=[DiscoveredDataset(schema_id=r.schema.id, dataset=r.schema.dataset, kind=r.schema.kind,
                                    version=r.schema.version, change=r.change, field_count=len(r.schema.fields),
                                    record_count=r.record_count) for r in results],
        suggestions_created=created,
    )


def sync(db: Session, connector: ConnectorConfig, actor_id: uuid.UUID, actor: str) -> SyncOut:
    from app.modules.schema_registry.service import active_schemas, store_records

    _require_configured(connector)
    schemas = active_schemas(db, connector.organization_id, connector.id)
    if not schemas:
        raise ConflictError("Discover the schema before syncing records.")
    limit = get_settings().sync_max_records_per_dataset
    started = time.perf_counter()
    adapter = get_adapter(connector)
    results, truncated = [], False
    try:
        fetched = {s.dataset: adapter.fetch_records(s.dataset, limit) for s in schemas}
    except ConnectorError as exc:
        _fail(db, connector, actor_id, actor, "connector.sync", exc, started)
        raise AppError(exc.message, code=f"connector_{exc.kind}", status_code=502) from None
    for s in schemas:
        rows = fetched[s.dataset]
        truncated = truncated or len(rows) >= limit
        results.append(store_records(db, connector, s, rows))
    connector.status = ConnectorStatus.connected
    connector.last_synced_at = utcnow()
    valid = sum(r["valid"] for r in results)
    invalid = sum(r["invalid"] for r in results)
    connector.status_message = f"Synced {valid + invalid} record(s): {valid} valid, {invalid} invalid."
    record_event(db, org_id=connector.organization_id, actor_user_id=actor_id, actor_label=actor,
                 action="connector.sync", target_type="connector", target_id=str(connector.id),
                 duration_ms=int((time.perf_counter() - started) * 1000),
                 details={"name": connector.name, "valid": valid, "invalid": invalid,
                          "datasets": len(results), "truncated": truncated}, commit=False)
    db.commit()
    return SyncOut(datasets=results, synced_at=connector.last_synced_at, truncated=truncated)


def preview(db: Session, connector: ConnectorConfig, dataset: str, limit: int) -> PreviewOut:
    """Read a few records straight from the source, for a named, already discovered dataset."""
    _require_configured(connector)
    known = db.scalar(select(SourceSchema.id).where(SourceSchema.connector_id == connector.id,
                                                    SourceSchema.dataset == dataset, SourceSchema.is_active.is_(True)))
    if known is None:
        raise NotFoundError(f"Dataset '{dataset}' has not been discovered for this connector.")
    try:
        records = get_adapter(connector).fetch_records(dataset, limit)
    except ConnectorError as exc:
        raise AppError(exc.message, code=f"connector_{exc.kind}", status_code=502) from None
    return PreviewOut(dataset=dataset, records=records[:limit], fetched_at=utcnow())
