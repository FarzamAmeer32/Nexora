"""The three read-only MCP lookup tools.

Each tool reads one ontology concept through retrieval.retrieve (approved
mappings, registered schema, live read-only source access) and filters the
canonical records with fixed, typed parameters. No tool accepts a query
language, a table name or a URL.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.mcp.context import ToolContext
from app.mcp.retrieval import Retrieved, retrieve
from app.modules.semantic.normalizer import ConversionError, convert

CustomerId = Annotated[str, Field(min_length=1, max_length=64)]


def _canonical_id(value: str) -> str:
    try:
        out = convert(value, "identifier")
    except ConversionError:
        out = None
    if not out:
        raise ValueError("must be a non-empty identifier")
    return out


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LookupCustomersInput(_Input):
    customer_id: CustomerId | None = Field(default=None, description="Exact customer ID, for example C-1001.")
    name: str | None = Field(default=None, min_length=2, max_length=120,
                             description="Part of the customer's name or company name (case-insensitive).")
    limit: int = Field(default=50, ge=1, le=500, description="Maximum number of customers to return.")

    @field_validator("customer_id")
    @classmethod
    def _cid(cls, v):
        return _canonical_id(v) if v is not None else None


class LookupOrdersInput(_Input):
    customer_ids: list[CustomerId] = Field(min_length=1, max_length=100,
                                           description="Customer IDs whose orders to return.")
    min_amount: float | None = Field(default=None, ge=0, description="Only orders of at least this amount.")
    ordered_from: date | None = Field(default=None, description="Only orders placed on or after this date.")
    ordered_to: date | None = Field(default=None, description="Only orders placed on or before this date.")
    limit: int = Field(default=200, ge=1, le=500, description="Maximum number of orders to return.")

    @field_validator("customer_ids")
    @classmethod
    def _cids(cls, v):
        return sorted({_canonical_id(x) for x in v})


class LookupInvoicesInput(_Input):
    customer_ids: list[CustomerId] = Field(min_length=1, max_length=100,
                                           description="Customer IDs whose invoices to return.")
    status: Literal["any", "unpaid", "paid"] = Field(
        default="any", description="'unpaid' means money is still owed (unpaid, overdue or partially paid).")
    limit: int = Field(default=200, ge=1, le=500, description="Maximum number of invoices to return.")

    @field_validator("customer_ids")
    @classmethod
    def _cids(cls, v):
        return sorted({_canonical_id(x) for x in v})


# -- helpers -------------------------------------------------------------------------

def _record(entity: dict) -> dict:
    return {**entity["properties"], "source": entity["source"]}


def _excluded(items: list[dict]) -> list[dict]:
    return [{"source_key": e["source"]["source_key"], "connector_name": e["source"]["connector_name"],
             "dataset": e["source"]["dataset"], "refs": e["refs"], "reasons": e["reasons"]} for e in items]


def _result(r: Retrieved, matched: list[dict], excluded: list[dict], limit: int, notes: list[str]) -> dict:
    cap = min(limit, get_settings().mcp_tool_max_limit)
    return {
        "concept": r.concept,
        "records": [_record(e) for e in matched[:cap]],
        "count": min(len(matched), cap),
        "total_matched": len(matched),
        "truncated": len(matched) > cap or r.truncated,
        "excluded": _excluded(excluded),
        "excluded_count": len(excluded),
        "sources": r.sources,
        "failures": r.failures,
        "notes": notes,
    }


def _related(e: dict, ids: set[str]) -> bool:
    return e["refs"].get("customer_id") in ids


# -- tools -----------------------------------------------------------------------------

def lookup_customers(db: Session, ctx: ToolContext, args: LookupCustomersInput) -> dict:
    r = retrieve(db, ctx.org_id, "Customer")
    needle = args.name.lower() if args.name else None
    matched, excluded = [], []
    for e in r.entities:
        p = e["properties"]
        if args.customer_id and p.get("customer_id") != args.customer_id:
            continue
        if needle and not any(needle in str(p.get(k) or "").lower() for k in ("name", "company")):
            continue
        matched.append(e)
    for e in r.excluded:
        if args.customer_id and e["refs"].get("customer_id") != args.customer_id:
            continue
        if args.customer_id or not needle:
            excluded.append(e)
    matched.sort(key=lambda e: e["properties"].get("customer_id") or "")
    return _result(r, matched, excluded, args.limit, [])


def lookup_orders(db: Session, ctx: ToolContext, args: LookupOrdersInput) -> dict:
    r = retrieve(db, ctx.org_id, "Order")
    ids = set(args.customer_ids)
    matched = []
    for e in r.entities:
        p = e["properties"]
        if p.get("customer_id") not in ids:
            continue
        if args.min_amount is not None and (p.get("amount") or 0) < args.min_amount:
            continue
        day = (p.get("ordered_at") or "")[:10]
        if args.ordered_from and (not day or day < args.ordered_from.isoformat()):
            continue
        if args.ordered_to and (not day or day > args.ordered_to.isoformat()):
            continue
        matched.append(e)
    excluded = [e for e in r.excluded if _related(e, ids)]
    unattributed = sum(1 for e in r.excluded if "customer_id" not in e["refs"])
    notes = [f"{unattributed} order record(s) failed validation and carry no customer reference."] if unattributed else []
    matched.sort(key=lambda e: (e["properties"].get("customer_id") or "", e["properties"].get("order_id") or ""))
    return _result(r, matched, excluded, args.limit, notes)


def lookup_invoices(db: Session, ctx: ToolContext, args: LookupInvoicesInput) -> dict:
    r = retrieve(db, ctx.org_id, "Invoice")
    ids = set(args.customer_ids)
    unpaid = get_settings().unpaid_status_set
    matched = []
    for e in r.entities:
        p = e["properties"]
        if p.get("customer_id") not in ids:
            continue
        is_unpaid = str(p.get("status") or "").strip().lower() in unpaid
        if args.status == "unpaid" and not is_unpaid:
            continue
        if args.status == "paid" and is_unpaid:
            continue
        matched.append(e)
    excluded = [e for e in r.excluded if _related(e, ids)]
    notes = [f"Statuses counted as unpaid: {', '.join(sorted(unpaid))}."] if args.status != "any" else []
    matched.sort(key=lambda e: (e["properties"].get("customer_id") or "", e["properties"].get("invoice_id") or ""))
    return _result(r, matched, excluded, args.limit, notes)
