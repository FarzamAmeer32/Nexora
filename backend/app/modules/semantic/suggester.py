"""Deterministic mapping suggestions.

Suggests which ontology concept a dataset represents and which concept
property each source field maps to. Suggestions are only proposals: an
administrator must approve them before the normalizer or the agent uses them.

The matcher is rule-based (no LLM) so results are explainable and repeatable:
  1. Dataset name vs concept names and aliases ("clients" -> Client -> Customer).
  2. "<concept or alias> + id/no/number/ref" fields become identifier properties
     ("client_ref" in an Order dataset -> Order.customer_id).
  3. Exact property-name matches, then a synonym table, then close spellings.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import re

ID_SUFFIXES = {"id", "no", "num", "number", "ref", "reference", "key", "code"}

# property name -> other names that commonly mean the same thing
SYNONYMS: dict[str, set[str]] = {
    "name": {"name", "full name", "customer name", "client name", "display name"},
    "company": {"company", "company name", "business", "business name", "organisation", "organization", "firm"},
    "email": {"email", "email address", "mail", "e mail"},
    "city": {"city", "town"},
    "segment": {"segment", "tier", "customer type"},
    "amount": {"amount", "total", "total amount", "amount due", "grand total", "price", "value", "order total",
               "invoice amount"},
    "currency": {"currency", "ccy", "currency code"},
    "status": {"status", "payment status", "state", "invoice status"},
    "due date": {"due date", "due", "due on", "payment due"},
    "ordered at": {"ordered at", "order date", "placed at", "purchase date", "date"},
    "issued at": {"issued at", "issued on", "issue date", "invoice date"},
    "created at": {"created at", "created", "created on", "signup date"},
}


def words(name: str) -> list[str]:
    """'accountHolderId' -> ['account', 'holder', 'id']; 'client_ref' -> ['client', 'ref']."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def phrase(name: str) -> str:
    return " ".join(words(name))


def singulars(word: str) -> set[str]:
    """Possible singular forms: 'purchases' -> {'purchase', 'purchas'}, 'entries' -> {'entry'}."""
    out = {word}
    if word.endswith("ies") and len(word) > 4:
        out.add(word[:-3] + "y")
    if word.endswith("es") and len(word) > 4:
        out.add(word[:-2])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        out.add(word[:-1])
    return out


def singular_phrases(name: str) -> set[str]:
    w = words(name)
    if not w:
        return set()
    return {" ".join([*w[:-1], s]) for s in singulars(w[-1])}


@dataclass
class ConceptView:
    id: object
    name: str
    aliases: list[str]
    properties: list[dict]

    def terms(self) -> set[str]:
        return {phrase(self.name), *(phrase(a) for a in self.aliases)}

    def key_property(self) -> str | None:
        return next((p["name"] for p in self.properties if p.get("is_key")), None)

    def has(self, prop: str) -> bool:
        return any(p["name"] == prop for p in self.properties)


@dataclass
class Suggestion:
    source_field: str
    source_type: str | None
    concept: ConceptView
    property_name: str
    confidence: float
    rationale: str


def match_concept(dataset: str, concepts: list[ConceptView]) -> tuple[ConceptView, str] | None:
    candidates = {phrase(dataset), *singular_phrases(dataset)}
    for c in concepts:
        for term in c.terms():
            if term in candidates:
                how = "its name" if term == phrase(c.name) else f"its alias '{term.title()}'"
                return c, f"Dataset '{dataset}' matches {how}"
    # Last word only: "crm_clients" -> "client"
    lasts = singulars(words(dataset)[-1]) if words(dataset) else set()
    for c in concepts:
        hit = lasts & c.terms()
        if hit:
            return c, f"Dataset '{dataset}' ends with '{hit.pop()}', which names {c.name}"
    return None


def _concept_by_term(term: str, concepts: list[ConceptView]) -> ConceptView | None:
    for c in concepts:
        if term in c.terms():
            return c
    return None


def suggest_field(field: str, ftype: str | None, target: ConceptView, concepts: list[ConceptView],
                  is_key: bool = False) -> Suggestion | None:
    w = words(field)
    p = " ".join(w)

    # 1. Identifier patterns: <concept term> + id suffix
    if len(w) >= 2 and w[-1] in ID_SUFFIXES:
        head = " ".join(w[:-1])
        ref = _concept_by_term(head, concepts)
        if ref is not None:
            if ref is target and target.key_property():
                return Suggestion(field, ftype, target, target.key_property(), 0.9,
                                  f"'{field}' is an identifier named after {target.name}")
            fk = f"{phrase(ref.name).replace(' ', '_')}_id"
            if ref is not target and target.has(fk):
                alias_note = "" if head == phrase(ref.name) else f" ('{head.title()}' is an alias of {ref.name})"
                return Suggestion(field, ftype, target, fk, 0.9,
                                  f"'{field}' references {ref.name}{alias_note}")
    if field == "_id" and is_key:
        return None  # Mongo's internal id is a storage detail; business keys are mapped instead.

    # 2. Exact property name
    for prop in target.properties:
        if phrase(prop["name"]) == p:
            return Suggestion(field, ftype, target, prop["name"], 0.95, f"Field name matches property '{prop['name']}'")

    # 3. Synonyms
    for prop in target.properties:
        syn = SYNONYMS.get(phrase(prop["name"]), set())
        if p in syn:
            return Suggestion(field, ftype, target, prop["name"], 0.8,
                              f"'{field}' is a common name for '{prop['name']}'")

    # 4. Close spelling
    best, score = None, 0.0
    for prop in target.properties:
        s = SequenceMatcher(None, phrase(prop["name"]), p).ratio()
        if s > score:
            best, score = prop, s
    if best is not None and score >= 0.82:
        return Suggestion(field, ftype, target, best["name"], round(score * 0.7, 2),
                          f"'{field}' is spelled like '{best['name']}'")
    return None


def suggest_for_dataset(dataset: str, fields: list[dict], key_fields: list[str],
                        concepts: list[ConceptView]) -> tuple[ConceptView | None, str | None, list[Suggestion]]:
    matched = match_concept(dataset, concepts)
    if matched is None:
        return None, None, []
    target, why = matched
    out: list[Suggestion] = []
    used: set[str] = set()
    for f in fields:
        s = suggest_field(f["name"], f.get("type"), target, concepts, is_key=f["name"] in key_fields)
        if s and s.property_name not in used:
            used.add(s.property_name)
            out.append(s)
    return target, why, out
