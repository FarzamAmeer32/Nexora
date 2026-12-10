"""Read one ontology concept live from the sources mapped to it.

This is the only path from an MCP tool to customer data. It never accepts a
query: it reads the datasets whose fields an administrator mapped to the
concept (approved mappings only), validates each record against the
registered schema, and normalizes it with the approved mappings. Records that
fail validation or normalization are excluded and reported, never guessed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    ConnectorConfig, ConnectorStatus, MappingStatus, OntologyConcept, SemanticMapping, SourceSchema,
)
from app.integrations.base import ConnectorError, to_jsonable
from app.integrations.registry import get_adapter
from app.modules.schema_registry import validation
from app.modules.schema_registry.service import source_key
from app.modules.semantic import normalizer


class RetrievalError(Exception):
    """Safe to show to users and to the model."""

    def __init__(self, code: str, message: str, *, failures: list[dict] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.failures = failures or []


@dataclass
class Retrieved:
    concept: str
    entities: list[dict] = field(default_factory=list)   # {"properties": {...}, "source": {...}}
    excluded: list[dict] = field(default_factory=list)   # {"source": {...}, "reasons": [...], "refs": {...}}
    sources: list[dict] = field(default_factory=list)    # one per dataset read
    failures: list[dict] = field(default_factory=list)   # datasets that could not be read
    truncated: bool = False


def find_concept(db: Session, org_id: uuid.UUID, name: str) -> OntologyConcept | None:
    """Match a concept by name or alias, case-insensitively."""
    wanted = name.strip().lower()
    for c in db.scalars(select(OntologyConcept).where(OntologyConcept.organization_id == org_id)).all():
        if c.name.lower() == wanted or any(a.lower() == wanted for a in c.aliases):
            return c
    return None


def _mapped_datasets(db: Session, org_id: uuid.UUID, concept: OntologyConcept) -> list[tuple[ConnectorConfig, str, list[dict]]]:
    rows = db.scalars(select(SemanticMapping).where(
        SemanticMapping.organization_id == org_id, SemanticMapping.concept_id == concept.id,
        SemanticMapping.status == MappingStatus.approved)).all()
    grouped: dict[tuple[uuid.UUID, str], list[dict]] = {}
    for m in rows:
        grouped.setdefault((m.connector_id, m.dataset), []).append(
            {"source_field": m.source_field, "property_name": m.property_name})
    out = []
    for (connector_id, dataset), mappings in sorted(grouped.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        connector = db.scalar(select(ConnectorConfig).where(ConnectorConfig.id == connector_id,
                                                            ConnectorConfig.organization_id == org_id))
        if connector is not None:
            out.append((connector, dataset, mappings))
    return out


def retrieve(db: Session, org_id: uuid.UUID, concept_name: str) -> Retrieved:
    concept = find_concept(db, org_id, concept_name)
    if concept is None:
        raise RetrievalError("concept_missing", f"The ontology has no '{concept_name}' concept.")
    datasets = _mapped_datasets(db, org_id, concept)
    if not datasets:
        raise RetrievalError(
            "no_approved_mappings",
            f"No source has approved mappings to {concept.name} yet. An administrator needs to approve "
            f"the {concept.name} mappings in Ontology Studio first.")

    cap = get_settings().sync_max_records_per_dataset
    cview = {"name": concept.name, "properties": concept.properties}
    identifier_props = {p["name"] for p in concept.properties if p.get("type") == "identifier"}
    out = Retrieved(concept=concept.name)
    for connector, dataset, mappings in datasets:
        ref = {"connector_id": str(connector.id), "connector_name": connector.name,
               "connector_type": connector.type.value, "dataset": dataset}
        if connector.status != ConnectorStatus.connected:
            out.failures.append({**ref, "code": "connector_unavailable",
                                 "message": f"{connector.name} is not connected (status: {connector.status.value})."})
            continue
        schema = db.scalar(select(SourceSchema).where(SourceSchema.connector_id == connector.id,
                                                      SourceSchema.dataset == dataset,
                                                      SourceSchema.is_active.is_(True)))
        if schema is None:
            out.failures.append({**ref, "code": "schema_missing",
                                 "message": f"'{dataset}' has no registered schema. Run discovery on {connector.name}."})
            continue
        started = time.perf_counter()
        try:
            rows = get_adapter(connector).fetch_records(dataset, cap)
        except ConnectorError as exc:
            out.failures.append({**ref, "code": f"connector_{exc.kind}", "message": f"{connector.name}: {exc.message}"})
            continue
        validator = validation.make_validator(schema.json_schema)
        kept = 0
        seen: set[str] = set()
        for raw in rows:
            payload = to_jsonable(raw)
            key = source_key(payload, schema.key_fields)
            if key in seen:
                continue
            seen.add(key)
            src = {**ref, "source_key": key}
            problems = validation.validate(validator, payload)
            entity, issues, complete = normalizer.normalize(payload, concept=cview, mappings=mappings, source=src)
            if problems or not complete:
                # Keep identifiers (and a status, when there is one) so callers can say which
                # business record was left out without exposing the rest of the payload.
                refs = {k: v for k, v in entity["properties"].items()
                        if (k in identifier_props or k == "status") and v is not None}
                reasons = [p["message"] for p in problems] + [i["message"] for i in issues]
                out.excluded.append({"source": src, "reasons": reasons[:5], "refs": refs})
                continue
            out.entities.append({"properties": entity["properties"], "lineage": entity["lineage"], "source": src})
            kept += 1
        out.truncated = out.truncated or len(rows) >= cap
        out.sources.append({**ref, "schema_version": schema.version, "fetched": len(rows), "used": kept,
                            "excluded": len(seen) - kept, "latency_ms": int((time.perf_counter() - started) * 1000)})
    if not out.sources:
        raise RetrievalError("sources_unavailable",
                             f"None of the sources for {concept.name} could be read: "
                             + "; ".join(f["message"] for f in out.failures), failures=out.failures)
    return out
