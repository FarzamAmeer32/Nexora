import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.core.errors import NotFoundError
from app.db.models import (
    ConnectorConfig, MappingStatus, NormalizationStatus, OntologyConcept, SemanticMapping, SourceRecord,
    SourceSchema,
)
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.connectors.service import get_connector
from app.modules.semantic import service
from app.modules.semantic.schemas import (
    EntityOut, EntityPage, MappingCreate, MappingEdit, MappingOut, ReviewBody, SuggestBody, SuggestOut,
)

router = APIRouter(tags=["semantic"])

def _out(db: Session, m: SemanticMapping, connectors: dict | None = None, concepts: dict | None = None,
         fields: dict | None = None) -> MappingOut:
    conn = (connectors or {}).get(m.connector_id) or db.get(ConnectorConfig, m.connector_id)
    concept = (concepts or {}).get(m.concept_id) or db.get(OntologyConcept, m.concept_id)
    key = (m.connector_id, m.dataset)
    if fields is not None and key in fields:
        current = fields[key]
    else:
        schema = db.scalar(select(SourceSchema).where(SourceSchema.connector_id == m.connector_id,
                                                      SourceSchema.dataset == m.dataset,
                                                      SourceSchema.is_active.is_(True)))
        current = {f["name"] for f in schema.fields} if schema else set()
        if fields is not None:
            fields[key] = current
    samples = []
    for payload in db.scalars(select(SourceRecord.payload).where(
            SourceRecord.connector_id == m.connector_id, SourceRecord.dataset == m.dataset)
            .order_by(SourceRecord.source_key).limit(3)).all():
        if m.source_field in payload:
            samples.append(payload[m.source_field])
    return MappingOut(
        id=m.id, connector_id=m.connector_id, connector_name=conn.name, connector_type=conn.type.value,
        dataset=m.dataset, source_field=m.source_field, source_type=m.source_type,
        field_in_current_schema=m.source_field in current, concept_id=m.concept_id, concept_name=concept.name,
        property_name=m.property_name, status=m.status.value, confidence=m.confidence, rationale=m.rationale,
        suggested_by=m.suggested_by, reviewed_by=m.reviewed_by, reviewed_at=m.reviewed_at,
        review_note=m.review_note, sample_values=samples, created_at=m.created_at,
    )


def _audit(db: Session, user: CurrentUser, action: str, m: SemanticMapping, extra: dict | None = None) -> None:
    concept = db.get(OntologyConcept, m.concept_id)
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action=action,
                 target_type="mapping", target_id=str(m.id),
                 details={"dataset": m.dataset, "source_field": m.source_field,
                          "target": f"{concept.name}.{m.property_name}", **(extra or {})}, commit=False)
    db.commit()


@router.get("/mappings", response_model=list[MappingOut])
def list_mappings(
    status: MappingStatus | None = None,
    connector_id: uuid.UUID | None = None,
    concept_id: uuid.UUID | None = None,
    user: CurrentUser = Depends(require_permission(P.mappings_read)),
    db: Session = Depends(get_db),
):
    q = select(SemanticMapping).where(SemanticMapping.organization_id == user.org_id)
    if status:
        q = q.where(SemanticMapping.status == status)
    if connector_id:
        q = q.where(SemanticMapping.connector_id == connector_id)
    if concept_id:
        q = q.where(SemanticMapping.concept_id == concept_id)
    rows = db.scalars(q.order_by(SemanticMapping.dataset, SemanticMapping.created_at)).all()
    connectors = {c.id: c for c in db.scalars(select(ConnectorConfig).where(
        ConnectorConfig.organization_id == user.org_id)).all()}
    concepts = {c.id: c for c in db.scalars(select(OntologyConcept).where(
        OntologyConcept.organization_id == user.org_id)).all()}
    fields: dict = {}
    return [_out(db, m, connectors, concepts, fields) for m in rows]


@router.post("/mappings", response_model=MappingOut, status_code=201)
def create_mapping(body: MappingCreate, user: CurrentUser = Depends(require_permission(P.mappings_review)), db: Session = Depends(get_db)):
    connector = get_connector(db, user.org_id, body.connector_id)
    m = service.create_manual(db, user.org_id, connector, body.dataset, body.source_field, body.concept_id,
                              body.property_name, user.email)
    _audit(db, user, "mapping.create", m)
    return _out(db, m)


@router.post("/mappings/suggest", response_model=SuggestOut)
def suggest(body: SuggestBody, user: CurrentUser = Depends(require_permission(P.mappings_review)), db: Session = Depends(get_db)):
    q = select(SourceSchema).where(SourceSchema.organization_id == user.org_id, SourceSchema.is_active.is_(True))
    if body.connector_id:
        get_connector(db, user.org_id, body.connector_id)
        q = q.where(SourceSchema.connector_id == body.connector_id)
    created = service.suggest_for_schemas(db, user.org_id, list(db.scalars(q).all()))
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="mapping.suggest",
                 details={"created": created}, commit=False)
    db.commit()
    return SuggestOut(created=created)


@router.patch("/mappings/{mapping_id}", response_model=MappingOut)
def edit_mapping(mapping_id: uuid.UUID, body: MappingEdit, user: CurrentUser = Depends(require_permission(P.mappings_review)),
                 db: Session = Depends(get_db)):
    m = service.get_mapping(db, user.org_id, mapping_id)
    service.edit(db, m, body.concept_id, body.property_name, user.email)
    _audit(db, user, "mapping.edit", m)
    return _out(db, m)


@router.post("/mappings/{mapping_id}/approve", response_model=MappingOut)
def approve_mapping(mapping_id: uuid.UUID, body: ReviewBody | None = None, user: CurrentUser = Depends(require_permission(P.mappings_review)),
                    db: Session = Depends(get_db)):
    m = service.get_mapping(db, user.org_id, mapping_id)
    service.approve(db, m, user.email, body.note if body else None)
    _audit(db, user, "mapping.approve", m)
    return _out(db, m)


@router.post("/mappings/{mapping_id}/reject", response_model=MappingOut)
def reject_mapping(mapping_id: uuid.UUID, body: ReviewBody | None = None, user: CurrentUser = Depends(require_permission(P.mappings_review)),
                   db: Session = Depends(get_db)):
    m = service.get_mapping(db, user.org_id, mapping_id)
    revoked = service.reject(db, m, user.email, body.note if body else None)
    _audit(db, user, "mapping.revoke" if revoked else "mapping.reject", m)
    return _out(db, m)


@router.get("/entities", response_model=EntityPage)
def list_entities(
    concept: str = Query(min_length=1, max_length=120),
    include_incomplete: bool = False,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_permission(P.entities_read)),
    db: Session = Depends(get_db),
):
    """Canonical (normalized) records of one concept, built only from approved mappings."""
    c = db.scalar(select(OntologyConcept).where(OntologyConcept.organization_id == user.org_id,
                                                func.lower(OntologyConcept.name) == concept.lower()))
    if c is None:
        raise NotFoundError(f"Concept '{concept}' not found.")
    datasets = db.execute(select(SemanticMapping.connector_id, SemanticMapping.dataset).where(
        SemanticMapping.organization_id == user.org_id, SemanticMapping.concept_id == c.id,
        SemanticMapping.status == MappingStatus.approved).distinct()).all()
    statuses = [NormalizationStatus.normalized]
    if include_incomplete:
        statuses.append(NormalizationStatus.incomplete)
    if not datasets:
        return EntityPage(concept=c.name, items=[], total=0, limit=limit, offset=offset)
    q = select(SourceRecord).where(
        SourceRecord.organization_id == user.org_id,
        SourceRecord.normalization_status.in_(statuses),
        or_(*[and_(SourceRecord.connector_id == cid, SourceRecord.dataset == ds) for cid, ds in datasets]),
    )
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(SourceRecord.dataset, SourceRecord.source_key).limit(limit).offset(offset)).all()
    items = [EntityOut(record_id=r.id, concept=c.name, properties=r.normalized["properties"],
                       lineage=r.normalized["lineage"], source=r.normalized["source"],
                       status=r.normalization_status.value, issues=r.normalization_issues) for r in rows]
    return EntityPage(concept=c.name, items=items, total=total, limit=limit, offset=offset)
