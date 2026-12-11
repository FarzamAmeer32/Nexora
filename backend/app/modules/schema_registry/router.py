import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.core.errors import ConflictError
from app.db.models import (
    ConnectorConfig, MappingStatus, OntologyConcept, SemanticMapping, SourceRecord, SourceSchema,
    ValidationStatus,
)
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.connectors.service import get_connector
from app.modules.schema_registry import service, validation
from app.modules.schema_registry.schemas import (
    FieldMappingRef, RecordOut, RecordPage, RecordStats, SchemaDetail, SchemaEdit, SchemaFieldOut, SchemaSummary,
    SchemaVersionOut, ValidateBody, ValidateOut,
)

router = APIRouter(tags=["schema registry"])


def _mappings(db: Session, schema: SourceSchema) -> list[SemanticMapping]:
    return list(db.scalars(select(SemanticMapping).where(
        SemanticMapping.connector_id == schema.connector_id, SemanticMapping.dataset == schema.dataset)).all())


def _summary(db: Session, s: SourceSchema, stats: dict, connectors: dict) -> SchemaSummary:
    c = connectors.get(s.connector_id) or db.get(ConnectorConfig, s.connector_id)
    maps = _mappings(db, s)
    counts = {st.value: 0 for st in MappingStatus}
    for m in maps:
        counts[m.status.value] += 1
    approved = [m for m in maps if m.status == MappingStatus.approved]
    concept = db.get(OntologyConcept, approved[0].concept_id).name if approved else None
    return SchemaSummary(
        id=s.id, connector_id=s.connector_id, connector_name=c.name, connector_type=c.type.value, dataset=s.dataset,
        kind=s.kind, version=s.version, origin=s.origin, field_count=len(s.fields), key_fields=s.key_fields,
        created_at=s.created_at, created_by=s.created_by, concept_name=concept,
        stats=RecordStats(**stats.get((s.connector_id, s.dataset), {})), mappings=counts,
    )


@router.get("/schemas", response_model=list[SchemaSummary])
def list_schemas(connector_id: uuid.UUID | None = None, user: CurrentUser = Depends(require_permission(P.schemas_read)),
                 db: Session = Depends(get_db)):
    stats = service.record_stats(db, user.org_id)
    connectors = {c.id: c for c in db.scalars(select(ConnectorConfig).where(
        ConnectorConfig.organization_id == user.org_id)).all()}
    return [_summary(db, s, stats, connectors) for s in service.active_schemas(db, user.org_id, connector_id)]


def _detail(db: Session, user: CurrentUser, s: SourceSchema) -> SchemaDetail:
    stats = service.record_stats(db, user.org_id)
    summary = _summary(db, s, stats, {})
    by_field = {m.source_field: m for m in _mappings(db, s) if m.status != MappingStatus.rejected}
    concepts = {c.id: c.name for c in db.scalars(select(OntologyConcept).where(
        OntologyConcept.organization_id == user.org_id)).all()}
    fields = []
    for f in s.fields:
        m = by_field.get(f["name"])
        ref = FieldMappingRef(mapping_id=m.id, concept_name=concepts.get(m.concept_id, "?"),
                              property_name=m.property_name, status=m.status.value) if m else None
        fields.append(SchemaFieldOut(**f, mapping=ref))
    return SchemaDetail(
        **summary.model_dump(), fields=fields, json_schema=s.json_schema,
        versions=[SchemaVersionOut(id=v.id, version=v.version, origin=v.origin, is_active=v.is_active,
                                   field_count=len(v.fields), created_at=v.created_at, created_by=v.created_by)
                  for v in service.versions(db, s)],
    )


@router.get("/schemas/{schema_id}", response_model=SchemaDetail)
def get_schema(schema_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.schemas_read)), db: Session = Depends(get_db)):
    return _detail(db, user, service.get_schema(db, user.org_id, schema_id))


@router.patch("/schemas/{schema_id}", response_model=SchemaDetail)
def edit_schema(schema_id: uuid.UUID, body: SchemaEdit, user: CurrentUser = Depends(require_permission(P.schemas_manage)),
                db: Session = Depends(get_db)):
    s = service.get_schema(db, user.org_id, schema_id)
    connector = get_connector(db, user.org_id, s.connector_id)
    if not s.is_active:
        raise ConflictError("Only the current version of a schema can be edited.")
    new = service.edit_schema(db, connector, s, [f.model_dump() for f in body.fields], user.email)
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="schema.edit",
                 target_type="schema", target_id=str(new.id),
                 details={"dataset": new.dataset, "version": new.version}, commit=False)
    db.commit()
    return _detail(db, user, new)


@router.post("/schemas/{schema_id}/validate", response_model=ValidateOut)
def validate_record(schema_id: uuid.UUID, body: ValidateBody, user: CurrentUser = Depends(require_permission(P.schemas_read)),
                    db: Session = Depends(get_db)):
    """Check a sample record against a schema version without storing anything."""
    s = service.get_schema(db, user.org_id, schema_id)
    problems = validation.validate(validation.make_validator(s.json_schema), body.record)
    return ValidateOut(valid=not problems, errors=problems)


@router.get("/records", response_model=RecordPage)
def list_records(
    connector_id: uuid.UUID,
    dataset: str = Query(min_length=1, max_length=200),
    validation_status: ValidationStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_permission(P.records_read)),
    db: Session = Depends(get_db),
):
    """Stored source records with their original payload, validation result and normalized form."""
    get_connector(db, user.org_id, connector_id)
    q = select(SourceRecord).where(SourceRecord.organization_id == user.org_id,
                                   SourceRecord.connector_id == connector_id, SourceRecord.dataset == dataset)
    if validation_status:
        q = q.where(SourceRecord.validation_status == validation_status)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(SourceRecord.validation_status.asc(), SourceRecord.source_key)
                      .limit(limit).offset(offset)).all()
    versions = {s.id: s.version for s in db.scalars(select(SourceSchema).where(
        SourceSchema.connector_id == connector_id, SourceSchema.dataset == dataset)).all()}
    items = [RecordOut(id=r.id, dataset=r.dataset, source_key=r.source_key, schema_version=versions.get(r.schema_id),
                       payload=r.payload, validation_status=r.validation_status.value,
                       validation_errors=r.validation_errors, normalization_status=r.normalization_status.value,
                       normalized=r.normalized, normalization_issues=r.normalization_issues, synced_at=r.synced_at)
             for r in rows]
    return RecordPage(items=items, total=total, limit=limit, offset=offset)
