"""The agent's structured plan, and a deterministic rule-based parser for it.

The LLM (or, in mock mode, the parser below) turns a question into an
AgentPlan. Everything after that is deterministic: which tools to call, how
records are joined, and every number in the answer.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Intent = Literal["customer_screen", "customer_overview", "unsupported"]
ConceptName = Literal["Customer", "Order", "Invoice"]


class AgentPlan(BaseModel):
    """What the user is asking for, in terms the platform can execute."""

    model_config = ConfigDict(extra="ignore")

    intent: Intent = Field(description=(
        "customer_screen: find customers by purchase total and/or unpaid invoices. "
        "customer_overview: show one customer's details, orders and invoices. "
        "unsupported: anything else."))
    concepts: list[ConceptName] = Field(default_factory=list, description="Business concepts the answer needs.")
    purchase_threshold: float | None = Field(default=None, ge=0, description="Purchase total to compare against.")
    comparison: Literal["gt", "gte"] = Field(default="gt", description="gt for 'more than', gte for 'at least'.")
    currency: str | None = Field(default=None, max_length=8, description="ISO currency code, e.g. PKR.")
    require_unpaid: bool = Field(default=False, description="Only customers with at least one unpaid invoice.")
    customer_id: str | None = Field(default=None, max_length=64)
    customer_name: str | None = Field(default=None, max_length=120)
    invoice_status: Literal["any", "unpaid", "paid"] = "any"
    reasoning: str = Field(default="", max_length=400, description="One sentence on how the question was read.")

    @field_validator("currency")
    @classmethod
    def _upper(cls, v):
        return v.strip().upper() if v else v


# JSON schema handed to the model for structured output.
def plan_json_schema() -> dict:
    return AgentPlan.model_json_schema()


_NUM = r"(?:rs\.?|pkr|₨|rupees?)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakh|lac|lacs|m|mn|million|crore)?\b"
_MULT = {"k": 1e3, "thousand": 1e3, "lakh": 1e5, "lac": 1e5, "lacs": 1e5, "m": 1e6, "mn": 1e6, "million": 1e6,
         "crore": 1e7}
_GT = r"(more than|over|above|greater than|exceeding|exceeds|exceeded|>)"
_GTE = r"(at least|minimum of|no less than|>=)"
_CUSTOMER_ID = re.compile(r"\b([a-z]{1,4})-?(\d{3,})\b", re.I)
_UNPAID = re.compile(r"\b(unpaid|not paid|outstanding|overdue|owe|owes|owing|due|pending payment|open invoices?)\b")
_PAID = re.compile(r"\b(paid|settled)\b")
_ORDER = re.compile(r"\b(order|orders|purchase|purchases|purchased|bought|spent|spend|sales)\b")
_INVOICE = re.compile(r"\b(invoice|invoices|bill|bills|billing|unpaid|outstanding|overdue)\b")
_CUSTOMER = re.compile(r"\b(customer|customers|client|clients|account holders?|buyers?)\b")
_NAME = re.compile(r"\b(?:for|of|about|named|called|customer|client)\s+([A-Z][\w.&'-]*(?:\s+[A-Z][\w.&'-]*){0,3})")


def _amount(text: str, op_pattern: str) -> float | None:
    m = re.search(op_pattern + r"\s*" + _NUM, text)
    if not m:
        return None
    value = float(m.group(2).replace(",", ""))
    return value * _MULT.get((m.group(3) or "").lower(), 1)


def rule_based_plan(question: str, aliases: dict[str, list[str]] | None = None) -> AgentPlan:
    """Deterministic reading of a question. Used by the mock LLM and as a fallback."""
    q = " ".join(question.split())
    low = q.lower()
    # Ontology aliases (e.g. "Bill" for Invoice) count as mentions of their concept.
    for concept, names in (aliases or {}).items():
        for alias in names:
            if alias and re.search(rf"\b{re.escape(alias.lower())}s?\b", low):
                low += f" {concept.lower()}"

    gte = _amount(low, _GTE)
    gt = _amount(low, _GT)
    threshold, comparison = (gte, "gte") if gte is not None else (gt, "gt")
    currency = "PKR" if re.search(r"\b(rs\.?|pkr|rupees?)\b|₨", low) else None
    wants_unpaid = bool(_UNPAID.search(low))
    wants_orders = bool(_ORDER.search(low))
    wants_invoices = bool(_INVOICE.search(low))
    cid = _CUSTOMER_ID.search(q)
    customer_id = f"{cid.group(1).upper()}-{cid.group(2)}" if cid else None

    if threshold is not None or (wants_unpaid and _CUSTOMER.search(low) and not customer_id):
        concepts = ["Customer"] + (["Order"] if threshold is not None else []) + (["Invoice"] if wants_unpaid else [])
        return AgentPlan(
            intent="customer_screen", concepts=concepts, purchase_threshold=threshold, comparison=comparison,
            currency=currency, require_unpaid=wants_unpaid,
            reasoning="Screen customers by " + " and ".join(
                (["purchase total"] if threshold is not None else []) + (["unpaid invoices"] if wants_unpaid else [])) + ".")

    name = None
    business = wants_orders or wants_invoices or bool(_CUSTOMER.search(low))
    if not customer_id and business:
        m = _NAME.search(q)
        if m and m.group(1).lower() not in {"orders", "invoices", "customers", "clients"}:
            name = m.group(1).strip(" ?.")
    if customer_id or name:
        status = "unpaid" if wants_unpaid else ("paid" if _PAID.search(low) and wants_invoices else "any")
        concepts = ["Customer"] + (["Order"] if wants_orders or not wants_invoices else []) + \
                   (["Invoice"] if wants_invoices or not wants_orders else [])
        return AgentPlan(intent="customer_overview", concepts=concepts, customer_id=customer_id, customer_name=name,
                         invoice_status=status, reasoning="Show one customer's records.")

    return AgentPlan(intent="unsupported", reasoning="The question does not match a supported analysis.")
