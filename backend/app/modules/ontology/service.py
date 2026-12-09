"""Ontology management: concepts, aliases, properties and relationships (organization-scoped)."""
from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.models import (
    ConnectorConfig, MappingStatus, OntologyConcept, OntologyRelationship, SemanticMapping,
)
from app.modules.ontology.schemas import (
    ConceptCreate, ConceptOut, ConceptProperty, ConceptUpdate, MappedField, RelationshipCreate, RelationshipUpdate,
)

# The MVP ontology. Created by the development seed for a new organization.
DEFAULT_ONTOLOGY = {
    "concepts": [
        {
            "name": "Customer", "aliases": ["Client", "Account Holder"], "position": (80, 200),
            "description": "A person or business that buys from the organization.",
            "properties": [
                {"name": "customer_id", "type": "identifier", "required": True, "is_key": True,
                 "description": "Business identifier shared across systems."},
                {"name": "name", "type": "string", "required": True, "description": "Contact or account name."},
                {"name": "company", "type": "string", "description": "Registered business name."},
                {"name": "email", "type": "string"},
                {"name": "city", "type": "string"},
                {"name": "segment", "type": "string"},
                {"name": "created_at", "type": "datetime"},
            ],
        },
        {
            "name": "Order", "aliases": ["Purchase"], "position": (520, 60),
            "description": "A purchase placed by a customer.",
            "properties": [
                {"name": "order_id", "type": "identifier", "required": True, "is_key": True},
                {"name": "customer_id", "type": "identifier", "required": True,
                 "description": "The customer who placed the order."},
                {"name": "amount", "type": "number", "required": True, "description": "Order total."},
                {"name": "currency", "type": "string"},
                {"name": "ordered_at", "type": "datetime"},
                {"name": "channel", "type": "string"},
            ],
        },
        {
            "name": "Invoice", "aliases": ["Bill"], "position": (520, 360),
            "description": "A bill issued to a customer, with its payment status.",
            "properties": [
                {"name": "invoice_id", "type": "identifier", "required": True, "is_key": True},
                {"name": "customer_id", "type": "identifier", "required": True},
                {"name": "amount", "type": "number", "required": True, "description": "Amount billed."},
                {"name": "currency", "type": "string"},
                {"name": "status", "type": "string", "required": True, "description": "Payment status."},
                {"name": "issued_at", "type": "datetime"},
                {"name": "due_date", "type": "datetime"},
            ],
        },
    ],
    "relationships": [
        {"source": "Customer", "target": "Order", "name": "has orders", "cardinality": "one_to_many",
         "source_property": "customer_id", "target_property": "customer_id"},
        {"source": "Customer", "target": "Invoice", "name": "has invoices", "cardinality": "one_to_many",
         "source_property": "customer_id", "target_property": "customer_id"},
    ],
}


def ensure_default_ontology(db: Session, org_id: uuid.UUID) -> list[str]:
    """Create the MVP concepts and relationships if the organization has no concepts yet."""
    if db.scalar(select(OntologyConcept.id).where(OntologyConcept.organization_id == org_id).limit(1)):
        return []
    by_name: dict[str, OntologyConcept] = {}
    for c in DEFAULT_ONTOLOGY["concepts"]:
        props = [ConceptProperty(**p).model_dump() for p in c["properties"]]
        concept = OntologyConcept(organization_id=org_id, name=c["name"], description=c["description"],
                                  aliases=c["aliases"], properties=props,
                                  position_x=c["position"][0], position_y=c["position"][1])
        db.add(concept)
        by_name[c["name"]] = concept
    db.flush()
    for r in DEFAULT_ONTOLOGY["relationships"]:
        db.add(OntologyRelationship(
            organization_id=org_id, source_concept_id=by_name[r["source"]].id,
            target_concept_id=by_name[r["target"]].id, name=r["name"], cardinality=r["cardinality"],
            source_property=r["source_property"], target_property=r["target_property"],
        ))
    db.flush()
    return ["ontology:Customer", "ontology:Order", "ontology:Invoice"]


# -- Queries -------------------------------------------------------------------

def list_concepts(db: Session, org_id: uuid.UUID) -> list[OntologyConcept]:
    return list(db.scalars(select(OntologyConcept).where(OntologyConcept.organization_id == org_id)
                           .order_by(OntologyConcept.created_at, OntologyConcept.name)).all())


def list_relationships(db: Session, org_id: uuid.UUID) -> list[OntologyRelationship]:
    return list(db.scalars(select(OntologyRelationship).where(OntologyRelationship.organization_id == org_id)
                           .order_by(OntologyRelationship.created_at)).all())


def get_concept(db: Session, org_id: uuid.UUID, concept_id: uuid.UUID) -> OntologyConcept:
    c = db.scalar(select(OntologyConcept).where(OntologyConcept.id == concept_id,
                                                OntologyConcept.organization_id == org_id))
    if c is None:
        raise NotFoundError("Concept not found.")
    return c


def get_relationship(db: Session, org_id: uuid.UUID, rel_id: uuid.UUID) -> OntologyRelationship:
    r = db.scalar(select(OntologyRelationship).where(OntologyRelationship.id == rel_id,
                                                     OntologyRelationship.organization_id == org_id))
    if r is None:
        raise NotFoundError("Relationship not found.")
    return r


def concept_out(db: Session, concept: OntologyConcept, *, with_fields: bool = True) -> ConceptOut:
    out = ConceptOut.model_validate(concept)
    if with_fields:
        rows = db.execute(
            select(SemanticMapping, ConnectorConfig)
            .join(ConnectorConfig, ConnectorConfig.id == SemanticMapping.connector_id)
            .where(SemanticMapping.organization_id == concept.organization_id,
                   SemanticMapping.concept_id == concept.id,
                   SemanticMapping.status != MappingStatus.rejected)
            .order_by(ConnectorConfig.name, SemanticMapping.dataset, SemanticMapping.source_field)
        ).all()
        out.mapped_fields = [
            MappedField(mapping_id=m.id, connector_id=c.id, connector_name=c.name, connector_type=c.type.value,
                        dataset=m.dataset, source_field=m.source_field, property_name=m.property_name,
                        status=m.status.value)
            for m, c in rows
        ]
    return out


# -- Validation helpers ------------------------------------------------------------

def _check_unique_terms(db: Session, org_id: uuid.UUID, name: str, aliases: list[str],
                        exclude: uuid.UUID | None = None) -> None:
    mine = {name.lower(), *(a.lower() for a in aliases)}
    if len(mine) != 1 + len(aliases):
        raise AppError("An alias cannot repeat the concept name.", code="invalid_alias", status_code=422)
    for other in list_concepts(db, org_id):
        if other.id == exclude:
            continue
        theirs = {other.name.lower(), *(a.lower() for a in other.aliases)}
        clash = mine & theirs
        if clash:
            raise ConflictError(f"'{clash.pop()}' is already used by the concept {other.name}.")


def _check_properties(props: list[ConceptProperty]) -> None:
    names = [p.name for p in props]
    if len(names) != len(set(names)):
        raise AppError("Property names must be unique within a concept.", code="invalid_property", status_code=422)
    if sum(1 for p in props if p.is_key) > 1:
        raise AppError("A concept can have only one key property.", code="invalid_property", status_code=422)


def _approved_props(db: Session, concept_id: uuid.UUID) -> set[str]:
    return set(db.scalars(select(SemanticMapping.property_name).where(
        SemanticMapping.concept_id == concept_id, SemanticMapping.status == MappingStatus.approved)).all())


# -- Commands --------------------------------------------------------------------

def create_concept(db: Session, org_id: uuid.UUID, body: ConceptCreate) -> OntologyConcept:
    _check_unique_terms(db, org_id, body.name, body.aliases)
    _check_properties(body.properties)
    c = OntologyConcept(organization_id=org_id, name=body.name.strip(), description=body.description,
                        aliases=body.aliases, properties=[p.model_dump() for p in body.properties],
                        position_x=body.position_x, position_y=body.position_y)
    db.add(c)
    db.flush()
    return c


def update_concept(db: Session, concept: OntologyConcept, body: ConceptUpdate) -> list[str]:
    changed: list[str] = []
    name = body.name.strip() if body.name is not None else concept.name
    aliases = body.aliases if body.aliases is not None else list(concept.aliases)
    if body.name is not None or body.aliases is not None:
        _check_unique_terms(db, concept.organization_id, name, aliases, exclude=concept.id)
    if name != concept.name:
        concept.name = name
        changed.append("name")
    if aliases != list(concept.aliases):
        concept.aliases = aliases
        changed.append("aliases")
    if body.description is not None and body.description != concept.description:
        concept.description = body.description
        changed.append("description")
    if body.properties is not None:
        _check_properties(body.properties)
        new_names = {p.name for p in body.properties}
        in_use = _approved_props(db, concept.id) - new_names
        if in_use:
            raise ConflictError(
                f"Property '{sorted(in_use)[0]}' has approved source mappings. Revoke them before removing it.")
        rel_props = set()
        for r in db.scalars(select(OntologyRelationship).where(or_(
                OntologyRelationship.source_concept_id == concept.id,
                OntologyRelationship.target_concept_id == concept.id))).all():
            if r.source_concept_id == concept.id and r.source_property:
                rel_props.add(r.source_property)
            if r.target_concept_id == concept.id and r.target_property:
                rel_props.add(r.target_property)
        if rel_props - new_names:
            raise ConflictError(
                f"Property '{sorted(rel_props - new_names)[0]}' is used by a relationship. Edit the relationship first.")
        concept.properties = [p.model_dump() for p in body.properties]
        changed.append("properties")
    db.flush()
    return changed


def delete_concept(db: Session, concept: OntologyConcept) -> None:
    rels = db.scalar(select(OntologyRelationship.id).where(or_(
        OntologyRelationship.source_concept_id == concept.id,
        OntologyRelationship.target_concept_id == concept.id)).limit(1))
    if rels:
        raise ConflictError(f"{concept.name} still has relationships. Delete them first.")
    if _approved_props(db, concept.id):
        raise ConflictError(f"{concept.name} has approved source mappings. Revoke them first.")
    # Suggested or rejected mappings for this concept go with it (cascade).
    for m in db.scalars(select(SemanticMapping).where(SemanticMapping.concept_id == concept.id)).all():
        db.delete(m)
    db.delete(concept)
    db.flush()


def _check_rel_props(source: OntologyConcept, target: OntologyConcept, sp: str | None, tp: str | None) -> None:
    if (sp is None) != (tp is None):
        raise AppError("Set both join properties or neither.", code="invalid_relationship", status_code=422)
    if sp and not any(p["name"] == sp for p in source.properties):
        raise AppError(f"{source.name} has no property '{sp}'.", code="invalid_relationship", status_code=422)
    if tp and not any(p["name"] == tp for p in target.properties):
        raise AppError(f"{target.name} has no property '{tp}'.", code="invalid_relationship", status_code=422)


def create_relationship(db: Session, org_id: uuid.UUID, body: RelationshipCreate) -> OntologyRelationship:
    source = get_concept(db, org_id, body.source_concept_id)
    target = get_concept(db, org_id, body.target_concept_id)
    _check_rel_props(source, target, body.source_property, body.target_property)
    dup = db.scalar(select(OntologyRelationship.id).where(
        OntologyRelationship.organization_id == org_id, OntologyRelationship.source_concept_id == source.id,
        OntologyRelationship.target_concept_id == target.id, OntologyRelationship.name == body.name.strip()))
    if dup:
        raise ConflictError("That relationship already exists.")
    r = OntologyRelationship(organization_id=org_id, source_concept_id=source.id, target_concept_id=target.id,
                             name=body.name.strip(), cardinality=body.cardinality, description=body.description,
                             source_property=body.source_property, target_property=body.target_property)
    db.add(r)
    db.flush()
    return r


def update_relationship(db: Session, rel: OntologyRelationship, body: RelationshipUpdate) -> list[str]:
    data = body.model_dump(exclude_unset=True)
    source = get_concept(db, rel.organization_id, rel.source_concept_id)
    target = get_concept(db, rel.organization_id, rel.target_concept_id)
    sp = data.get("source_property", rel.source_property)
    tp = data.get("target_property", rel.target_property)
    _check_rel_props(source, target, sp, tp)
    changed = []
    for key, value in data.items():
        if key in ("name",) and value is not None:
            value = value.strip()
        if value is None and key in ("name", "cardinality", "description"):
            continue
        if getattr(rel, key) != value:
            setattr(rel, key, value)
            changed.append(key)
    db.flush()
    return changed
