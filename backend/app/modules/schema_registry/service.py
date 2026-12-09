"""Schema registry: versioned dataset schemas, record validation and storage."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.db.models import (
    ConnectorConfig, NormalizationStatus, SourceRecord, SourceSchema, ValidationStatus,
)
from app.integrations.base import DatasetInfo
from app.modules.schema_registry import validation
from app.modules.semantic.service import normalize_records


@dataclass
class RegisterResult:
    schema: SourceSchema
    change: str  # new | new_version | unchanged
    record_count: int | None


def active_schemas(db: Session, org_id: uuid.UUID, connector_id: uuid.UUID | None = None) -> list[SourceSchema]:
    q = select(SourceSchema).where(SourceSchema.organization_id == org_id, SourceSchema.is_active.is_(True))
    if connector_id:
        q = q.where(SourceSchema.connector_id == connector_id)
    return list(db.scalars(q.order_by(SourceSchema.dataset)).all())


def get_schema(db: Session, org_id: uuid.UUID, schema_id: uuid.UUID) -> SourceSchema:
    s = db.scalar(select(SourceSchema).where(SourceSchema.id == schema_id, SourceSchema.organization_id == org_id))
    if s is None:
        raise NotFoundError("Schema not found.")
    return s


def versions(db: Session, schema: SourceSchema) -> list[SourceSchema]:
    return list(db.scalars(select(SourceSchema).where(
        SourceSchema.connector_id == schema.connector_id, SourceSchema.dataset == schema.dataset)
        .order_by(SourceSchema.version.desc())).all())


def _new_version(db: Session, connector: ConnectorConfig, dataset: str, kind: str, fields: list[dict],
                 key_fields: list[str], actor: str, origin: str, previous: SourceSchema | None) -> SourceSchema:
    if previous is not None:
        previous.is_active = False
    s = SourceSchema(
        organization_id=connector.organization_id, connector_id=connector.id, dataset=dataset, kind=kind,
        version=(previous.version + 1) if previous else 1, is_active=True, key_fields=key_fields, fields=fields,
        json_schema=validation.build_json_schema(dataset, fields),
        fingerprint=validation.fingerprint(fields, key_fields), origin=origin, created_by=actor,
    )
    db.add(s)
    db.flush()
    return s


def register_discovered(db: Session, connector: ConnectorConfig, datasets: list[DatasetInfo],
                        actor: str) -> list[RegisterResult]:
    out: list[RegisterResult] = []
    for ds in datasets:
        fields = [f.as_dict() for f in ds.fields]
        current = db.scalar(select(SourceSchema).where(
            SourceSchema.connector_id == connector.id, SourceSchema.dataset == ds.name,
            SourceSchema.is_active.is_(True)))
        fp = validation.fingerprint(fields, ds.key_fields)
        if current is not None and current.origin == "discovered" and current.fingerprint == fp:
            out.append(RegisterResult(current, "unchanged", ds.record_count))
            continue
        if current is not None and current.origin == "edited":
            # An administrator edited this schema. Keep their version unless the source's field set changed.
            if {f["name"] for f in current.fields} == {f["name"] for f in fields}:
                out.append(RegisterResult(current, "unchanged", ds.record_count))
                continue
        s = _new_version(db, connector, ds.name, ds.kind, fields, ds.key_fields, actor, "discovered", current)
        out.append(RegisterResult(s, "new" if current is None else "new_version", ds.record_count))
    return out


def edit_schema(db: Session, connector: ConnectorConfig, schema: SourceSchema, updates: list[dict],
                actor: str) -> SourceSchema:
    """Apply admin edits (type and required flag per field) as a new version and re-validate stored records."""
    by_name = {u["name"]: u for u in updates}
    unknown = set(by_name) - {f["name"] for f in schema.fields}
    if unknown:
        raise NotFoundError(f"Field '{sorted(unknown)[0]}' is not in this schema.")
    fields = []
    for f in schema.fields:
        u = by_name.get(f["name"])
        fields.append({**f, "type": u["type"], "required": u["required"]} if u else dict(f))
    s = _new_version(db, connector, schema.dataset, schema.kind, fields, schema.key_fields, actor, "edited", schema)
    revalidate(db, connector, s)
    return s


def source_key(record: dict, key_fields: list[str]) -> str:
    if key_fields and all(record.get(k) is not None for k in key_fields):
        return "|".join(str(record[k]) for k in key_fields)[:300]
    digest = hashlib.sha256(json.dumps(record, sort_keys=True, default=str).encode()).hexdigest()[:32]
    return f"sha256:{digest}"


def store_records(db: Session, connector: ConnectorConfig, schema: SourceSchema, records: list[dict]) -> dict:
    """Validate and upsert records. Records no longer returned by the source are removed."""
    validator = validation.make_validator(schema.json_schema)
    existing = {r.source_key: r for r in db.scalars(select(SourceRecord).where(
        SourceRecord.connector_id == connector.id, SourceRecord.dataset == schema.dataset)).all()}
    now = utcnow()
    seen: set[str] = set()
    touched: list[SourceRecord] = []
    valid = invalid = 0
    for payload in records:
        key = source_key(payload, schema.key_fields)
        if key in seen:
            continue
        seen.add(key)
        problems = validation.validate(validator, payload)
        status = ValidationStatus.invalid if problems else ValidationStatus.valid
        valid += status == ValidationStatus.valid
        invalid += status == ValidationStatus.invalid
        rec = existing.get(key)
        if rec is None:
            rec = SourceRecord(organization_id=connector.organization_id, connector_id=connector.id,
                               dataset=schema.dataset, source_key=key,
                               normalization_status=NormalizationStatus.unmapped, normalization_issues=[])
            db.add(rec)
        rec.schema_id = schema.id
        rec.payload = payload
        rec.validation_status = status
        rec.validation_errors = problems
        rec.synced_at = now
        touched.append(rec)
    removed = 0
    for key, rec in existing.items():
        if key not in seen:
            db.delete(rec)
            removed += 1
    db.flush()
    normalize_records(db, connector, schema.dataset, touched)
    db.flush()
    normalized = sum(1 for r in touched if r.normalization_status == NormalizationStatus.normalized)
    incomplete = sum(1 for r in touched if r.normalization_status == NormalizationStatus.incomplete)
    return {"dataset": schema.dataset, "fetched": len(records), "stored": len(touched), "valid": valid,
            "invalid": invalid, "normalized": normalized, "incomplete": incomplete, "removed": removed}


def revalidate(db: Session, connector: ConnectorConfig, schema: SourceSchema) -> None:
    validator = validation.make_validator(schema.json_schema)
    recs = list(db.scalars(select(SourceRecord).where(
        SourceRecord.connector_id == connector.id, SourceRecord.dataset == schema.dataset)).all())
    for r in recs:
        problems = validation.validate(validator, r.payload)
        r.schema_id = schema.id
        r.validation_errors = problems
        r.validation_status = ValidationStatus.invalid if problems else ValidationStatus.valid
    normalize_records(db, connector, schema.dataset, recs)
    db.flush()


def record_stats(db: Session, org_id: uuid.UUID) -> dict[tuple[uuid.UUID, str], dict[str, int]]:
    rows = db.execute(select(SourceRecord.connector_id, SourceRecord.dataset, SourceRecord.validation_status,
                             SourceRecord.normalization_status, func.count())
                      .where(SourceRecord.organization_id == org_id)
                      .group_by(SourceRecord.connector_id, SourceRecord.dataset, SourceRecord.validation_status,
                                SourceRecord.normalization_status)).all()
    out: dict = {}
    for cid, ds, vs, ns, n in rows:
        s = out.setdefault((cid, ds), {"total": 0, "valid": 0, "invalid": 0, "normalized": 0, "incomplete": 0})
        s["total"] += n
        s[vs.value] += n
        if ns.value in ("normalized", "incomplete"):
            s[ns.value] += n
    return out
