"""Semantic mappings (suggest, review, approve) and normalization of stored records."""
from __future__ import annotations

from collections import defaultdict
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.base import utcnow
from app.db.models import (
    ConnectorConfig, MappingStatus, NormalizationStatus, OntologyConcept, SemanticMapping, SourceRecord,
    SourceSchema, ValidationStatus,
)
from app.modules.semantic import normalizer
from app.modules.semantic.suggester import ConceptView, suggest_for_dataset


def concept_views(db: Session, org_id: uuid.UUID) -> list[ConceptView]:
    concepts = db.scalars(select(OntologyConcept).where(OntologyConcept.organization_id == org_id)
                          .order_by(OntologyConcept.created_at)).all()
    return [ConceptView(id=c.id, name=c.name, aliases=list(c.aliases), properties=list(c.properties)) for c in concepts]


def get_mapping(db: Session, org_id: uuid.UUID, mapping_id: uuid.UUID) -> SemanticMapping:
    m = db.scalar(select(SemanticMapping).where(SemanticMapping.id == mapping_id,
                                                SemanticMapping.organization_id == org_id))
    if m is None:
        raise NotFoundError("Mapping not found.")
    return m


def _concept(db: Session, org_id: uuid.UUID, concept_id: uuid.UUID) -> OntologyConcept:
    c = db.scalar(select(OntologyConcept).where(OntologyConcept.id == concept_id,
                                                OntologyConcept.organization_id == org_id))
    if c is None:
        raise NotFoundError("Concept not found.")
    return c


def _check_property(concept: OntologyConcept, prop: str) -> None:
    if not any(p["name"] == prop for p in concept.properties):
        raise AppError(f"{concept.name} has no property '{prop}'.", code="invalid_property", status_code=422)


# -- Suggestions -------------------------------------------------------------------

def suggest_for_schemas(db: Session, org_id: uuid.UUID, schemas: list[SourceSchema]) -> int:
    """Create suggestions for fields that have no mapping yet. Reviewed mappings are never touched."""
    views = concept_views(db, org_id)
    created = 0
    for schema in schemas:
        existing = {m.source_field: m for m in db.scalars(select(SemanticMapping).where(
            SemanticMapping.connector_id == schema.connector_id, SemanticMapping.dataset == schema.dataset)).all()}
        # Respect a concept the admin already chose for this dataset.
        approved_concepts = {m.concept_id for m in existing.values() if m.status == MappingStatus.approved}
        target, why, suggestions = suggest_for_dataset(schema.dataset, schema.fields, schema.key_fields, views)
        if target is None or (approved_concepts and target.id not in approved_concepts):
            continue
        for s in suggestions:
            if s.source_field in existing:
                continue
            db.add(SemanticMapping(
                organization_id=org_id, connector_id=schema.connector_id, dataset=schema.dataset,
                source_field=s.source_field, source_type=s.source_type, concept_id=s.concept.id,
                property_name=s.property_name, status=MappingStatus.suggested, confidence=s.confidence,
                rationale=f"{why}. {s.rationale}.", suggested_by="system",
            ))
            created += 1
    db.flush()
    return created


# -- Review --------------------------------------------------------------------------

def _dataset_concept_conflict(db: Session, m: SemanticMapping, concept_id: uuid.UUID) -> None:
    others = db.scalars(select(SemanticMapping).where(
        SemanticMapping.connector_id == m.connector_id, SemanticMapping.dataset == m.dataset,
        SemanticMapping.status == MappingStatus.approved, SemanticMapping.id != m.id)).all()
    for o in others:
        if o.concept_id != concept_id:
            name = db.get(OntologyConcept, o.concept_id).name
            raise ConflictError(
                f"Dataset '{m.dataset}' is already mapped to {name}. A dataset maps to one concept; "
                "revoke those mappings first.")


def _duplicate_target(db: Session, m: SemanticMapping, concept_id: uuid.UUID, prop: str) -> None:
    dup = db.scalar(select(SemanticMapping).where(
        SemanticMapping.connector_id == m.connector_id, SemanticMapping.dataset == m.dataset,
        SemanticMapping.status == MappingStatus.approved, SemanticMapping.concept_id == concept_id,
        SemanticMapping.property_name == prop, SemanticMapping.id != m.id))
    if dup:
        raise ConflictError(f"'{dup.source_field}' is already the approved source of '{prop}' in this dataset.")


def approve(db: Session, m: SemanticMapping, actor: str, note: str | None) -> None:
    concept = _concept(db, m.organization_id, m.concept_id)
    _check_property(concept, m.property_name)
    _dataset_concept_conflict(db, m, m.concept_id)
    _duplicate_target(db, m, m.concept_id, m.property_name)
    m.status = MappingStatus.approved
    m.reviewed_by, m.reviewed_at, m.review_note = actor, utcnow(), note
    db.flush()
    renormalize_dataset(db, m.organization_id, m.connector_id, m.dataset)


def reject(db: Session, m: SemanticMapping, actor: str, note: str | None) -> bool:
    was_approved = m.status == MappingStatus.approved
    m.status = MappingStatus.rejected
    m.reviewed_by, m.reviewed_at, m.review_note = actor, utcnow(), note
    db.flush()
    if was_approved:
        renormalize_dataset(db, m.organization_id, m.connector_id, m.dataset)
    return was_approved


def edit(db: Session, m: SemanticMapping, concept_id: uuid.UUID, prop: str, actor: str) -> None:
    """Change the target. The mapping goes back to 'suggested' and needs approval again."""
    concept = _concept(db, m.organization_id, concept_id)
    _check_property(concept, prop)
    was_approved = m.status == MappingStatus.approved
    m.concept_id, m.property_name = concept.id, prop
    m.status = MappingStatus.suggested
    m.suggested_by, m.confidence = actor, None
    m.rationale = f"Edited by {actor}."
    m.reviewed_by = m.reviewed_at = m.review_note = None
    db.flush()
    if was_approved:
        renormalize_dataset(db, m.organization_id, m.connector_id, m.dataset)


def create_manual(db: Session, org_id: uuid.UUID, connector: ConnectorConfig, dataset: str, field: str,
                  concept_id: uuid.UUID, prop: str, actor: str) -> SemanticMapping:
    schema = db.scalar(select(SourceSchema).where(
        SourceSchema.connector_id == connector.id, SourceSchema.dataset == dataset, SourceSchema.is_active.is_(True)))
    if schema is None:
        raise NotFoundError(f"Dataset '{dataset}' has not been discovered for {connector.name}.")
    f = next((f for f in schema.fields if f["name"] == field), None)
    if f is None:
        raise NotFoundError(f"Field '{field}' is not in the current schema of '{dataset}'.")
    concept = _concept(db, org_id, concept_id)
    _check_property(concept, prop)
    if db.scalar(select(SemanticMapping.id).where(SemanticMapping.connector_id == connector.id,
                                                  SemanticMapping.dataset == dataset,
                                                  SemanticMapping.source_field == field)):
        raise ConflictError(f"'{field}' already has a mapping. Edit that one instead.")
    m = SemanticMapping(organization_id=org_id, connector_id=connector.id, dataset=dataset, source_field=field,
                        source_type=f.get("type"), concept_id=concept.id, property_name=prop,
                        status=MappingStatus.suggested, confidence=None, rationale=f"Added by {actor}.",
                        suggested_by=actor)
    db.add(m)
    db.flush()
    return m


# -- Normalization ---------------------------------------------------------------------

def approved_mappings(db: Session, connector_id: uuid.UUID, dataset: str) -> list[SemanticMapping]:
    return list(db.scalars(select(SemanticMapping).where(
        SemanticMapping.connector_id == connector_id, SemanticMapping.dataset == dataset,
        SemanticMapping.status == MappingStatus.approved)).all())


def normalize_records(db: Session, connector: ConnectorConfig, dataset: str, records: list[SourceRecord]) -> None:
    mappings = approved_mappings(db, connector.id, dataset)
    concept_ids = {m.concept_id for m in mappings}
    concept = db.get(OntologyConcept, next(iter(concept_ids))) if len(concept_ids) == 1 else None
    cview = {"name": concept.name, "properties": concept.properties} if concept else None
    mlist = [{"source_field": m.source_field, "property_name": m.property_name} for m in mappings]
    for r in records:
        if cview is None:
            r.normalization_status, r.normalized, r.normalization_issues = NormalizationStatus.unmapped, None, []
            continue
        if r.validation_status != ValidationStatus.valid:
            r.normalization_status, r.normalized = NormalizationStatus.skipped, None
            r.normalization_issues = [{"message": "Record failed schema validation, so it is not normalized."}]
            continue
        source = {"connector_id": str(connector.id), "connector_name": connector.name,
                  "connector_type": connector.type.value, "dataset": dataset, "source_key": r.source_key}
        entity, issues, complete = normalizer.normalize(r.payload, concept=cview, mappings=mlist, source=source)
        r.normalized = entity
        r.normalization_issues = issues
        r.normalization_status = NormalizationStatus.normalized if complete else NormalizationStatus.incomplete


def renormalize_dataset(db: Session, org_id: uuid.UUID, connector_id: uuid.UUID, dataset: str) -> None:
    connector = db.get(ConnectorConfig, connector_id)
    records = list(db.scalars(select(SourceRecord).where(
        SourceRecord.organization_id == org_id, SourceRecord.connector_id == connector_id,
        SourceRecord.dataset == dataset)).all())
    normalize_records(db, connector, dataset, records)
    db.flush()


def mapping_counts(db: Session, org_id: uuid.UUID) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for status in db.scalars(select(SemanticMapping.status).where(SemanticMapping.organization_id == org_id)).all():
        counts[status.value] += 1
    return counts
