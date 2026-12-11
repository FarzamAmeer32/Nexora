import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, require_permission
from app.core.permissions import P
from app.db.session import get_db
from app.modules.audit.service import record_event
from app.modules.ontology import service
from app.modules.ontology.schemas import (
    ConceptCreate, ConceptOut, ConceptUpdate, LayoutUpdate, OntologyOut, RelationshipCreate, RelationshipOut,
    RelationshipUpdate,
)

router = APIRouter(prefix="/ontology", tags=["ontology"])

def _audit(db: Session, user: CurrentUser, action: str, target_type: str, target_id, details: dict) -> None:
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action=action,
                 target_type=target_type, target_id=str(target_id), details=details, commit=False)
    db.commit()


@router.get("", response_model=OntologyOut)
def get_ontology(user: CurrentUser = Depends(require_permission(P.ontology_read)), db: Session = Depends(get_db)):
    return OntologyOut(
        concepts=[service.concept_out(db, c) for c in service.list_concepts(db, user.org_id)],
        relationships=[RelationshipOut.model_validate(r) for r in service.list_relationships(db, user.org_id)],
    )


@router.get("/concepts/{concept_id}", response_model=ConceptOut)
def get_concept(concept_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.ontology_read)), db: Session = Depends(get_db)):
    return service.concept_out(db, service.get_concept(db, user.org_id, concept_id))


@router.post("/concepts", response_model=ConceptOut, status_code=201)
def create_concept(body: ConceptCreate, user: CurrentUser = Depends(require_permission(P.ontology_manage)), db: Session = Depends(get_db)):
    c = service.create_concept(db, user.org_id, body)
    _audit(db, user, "ontology.concept.create", "concept", c.id, {"name": c.name})
    return service.concept_out(db, c)


@router.patch("/concepts/{concept_id}", response_model=ConceptOut)
def update_concept(concept_id: uuid.UUID, body: ConceptUpdate, user: CurrentUser = Depends(require_permission(P.ontology_manage)),
                   db: Session = Depends(get_db)):
    c = service.get_concept(db, user.org_id, concept_id)
    changed = service.update_concept(db, c, body)
    _audit(db, user, "ontology.concept.update", "concept", c.id, {"name": c.name, "fields": changed})
    return service.concept_out(db, c)


@router.delete("/concepts/{concept_id}", status_code=204)
def delete_concept(concept_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.ontology_manage)), db: Session = Depends(get_db)):
    c = service.get_concept(db, user.org_id, concept_id)
    name = c.name
    service.delete_concept(db, c)
    _audit(db, user, "ontology.concept.delete", "concept", concept_id, {"name": name})
    return Response(status_code=204)


@router.put("/layout", status_code=204)
def save_layout(body: LayoutUpdate, user: CurrentUser = Depends(require_permission(P.ontology_manage)), db: Session = Depends(get_db)):
    concepts = {c.id: c for c in service.list_concepts(db, user.org_id)}
    for pos in body.positions:
        c = concepts.get(pos.id)
        if c is not None:
            c.position_x, c.position_y = pos.x, pos.y
    db.commit()
    return Response(status_code=204)


@router.post("/relationships", response_model=RelationshipOut, status_code=201)
def create_relationship(body: RelationshipCreate, user: CurrentUser = Depends(require_permission(P.ontology_manage)), db: Session = Depends(get_db)):
    r = service.create_relationship(db, user.org_id, body)
    _audit(db, user, "ontology.relationship.create", "relationship", r.id, {"name": r.name})
    return RelationshipOut.model_validate(r)


@router.patch("/relationships/{rel_id}", response_model=RelationshipOut)
def update_relationship(rel_id: uuid.UUID, body: RelationshipUpdate, user: CurrentUser = Depends(require_permission(P.ontology_manage)),
                        db: Session = Depends(get_db)):
    r = service.get_relationship(db, user.org_id, rel_id)
    changed = service.update_relationship(db, r, body)
    _audit(db, user, "ontology.relationship.update", "relationship", r.id, {"name": r.name, "fields": changed})
    return RelationshipOut.model_validate(r)


@router.delete("/relationships/{rel_id}", status_code=204)
def delete_relationship(rel_id: uuid.UUID, user: CurrentUser = Depends(require_permission(P.ontology_manage)), db: Session = Depends(get_db)):
    r = service.get_relationship(db, user.org_id, rel_id)
    name = r.name
    db.delete(r)
    db.flush()
    _audit(db, user, "ontology.relationship.delete", "relationship", rel_id, {"name": name})
    return Response(status_code=204)
