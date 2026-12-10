"""Facts for the answer writer, a deterministic template answer, and the grounding check.

The answer shown to the user is either the template (built only from computed
results) or a model-written answer that passed verify(): every number and every
business identifier in it must appear in the facts.
"""
from __future__ import annotations

import re

from app.agent.plan import AgentPlan

_NUMBER = re.compile(r"(?<![\w-])\d[\d,]*(?:\.\d+)?")
_IDENT = re.compile(r"\b[A-Z]{1,4}-\d{3,}\b")


def build_facts(plan: AgentPlan, result: dict | None, warnings: list[str], failures: list[str]) -> dict:
    facts: dict = {"intent": plan.intent, "warnings": warnings, "unavailable_sources": failures}
    if not result:
        return facts
    if result["kind"] == "customer_screen":
        facts["criteria"] = result["criteria"]["description"]
        facts["summary"] = result["summary"]
        facts["matches"] = [{
            "customer": r["customer_name"], "customer_id": r["customer_id"], "company": r["company"],
            "total_purchases": r["total_purchases_display"], "orders": r["order_count"],
            "unpaid_invoices": r["unpaid_invoice_count"], "unpaid_amount": r["unpaid_amount_display"],
            "invoice_ids": r["invoice_refs"], "sources": r["source_systems"]} for r in result["rows"]]
        facts["needs_review"] = [{"customer": n["customer_name"], "customer_id": n["customer_id"]}
                                 for n in result["needs_review"]]
    else:
        facts["customer"] = result.get("customer")
        facts["candidates"] = result.get("candidates")
        facts["totals"] = result.get("totals")
        facts["order_ids"] = [o.get("order_id") for o in result.get("orders", [])]
        facts["invoices"] = [{"invoice_id": i.get("invoice_id"), "status": i.get("status")}
                             for i in result.get("invoices", [])]
    return facts


def template_answer(plan: AgentPlan, result: dict | None, warnings: list[str], failures: list[str],
                    blocked: str | None = None) -> str:
    if blocked:
        return blocked
    if plan.intent == "unsupported" or result is None:
        return ("I can answer questions about customers, their orders and their invoices, for example: "
                "\"Show me customers who have purchased more than Rs. 100,000 and have unpaid invoices\" or "
                "\"Show the orders and invoices for C-1004\". I can't help with that question.")
    parts: list[str] = []
    if result["kind"] == "customer_screen":
        rows, s = result["rows"], result["summary"]
        crit = result["criteria"]["description"] or "match"
        if rows:
            names = "\n".join(
                f"• {r['customer_name'] or r['customer_id']} ({r['customer_id']}): {r['total_purchases_display']} "
                f"purchased" + (f", {r['unpaid_invoice_count']} unpaid invoice(s) totalling {r['unpaid_amount_display']}"
                                if r["unpaid_invoice_count"] else "")
                for r in rows)
            parts.append(f"{len(rows)} of {s['customers_evaluated']} customers {crit}:\n{names}\n")
        else:
            parts.append(f"None of the {s['customers_evaluated']} customers {crit}.")
        if result["needs_review"]:
            ids = ", ".join(f"{n['customer_name'] or n['customer_id']} ({n['customer_id']})" for n in result["needs_review"])
            parts.append(f"Needs review: {ids}, because a related record failed validation.")
        return "".join(p if p.endswith("\n") else p + " " for p in parts).strip() + (
            "\nNot available: " + "; ".join(failures) + "." if failures else "")
    else:
        c = result.get("customer")
        if c is None:
            cands = result.get("candidates") or []
            if not cands:
                return "I couldn't find that customer in the customer database."
            listed = ", ".join(f"{x['customer_name']} ({x['customer_id']})" for x in cands)
            return f"Several customers match: {listed}. Ask again with one customer ID."
        t = result["totals"]
        parts.append(f"{c.get('name') or c.get('customer_id')} ({c.get('customer_id')})"
                     + (f", {c['company']}" if c.get("company") else "") + ".")
        if t["order_count"] is not None:
            parts.append(f"{t['order_count']} order(s) totalling {t['total_purchases_display']}.")
        if t["invoice_count"] is not None:
            parts.append(f"{t['invoice_count']} invoice(s), {t['unpaid_invoice_count']} unpaid "
                         f"({t['unpaid_amount_display']} outstanding).")
    if failures:
        parts.append("Not available: " + "; ".join(failures) + ".")
    return " ".join(parts)


def _allowed_tokens(facts: dict) -> tuple[set[str], set[str]]:
    blob = repr(facts)
    numbers = {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(blob)}
    # Small counting words like "1" or "2" are common in prose; counts must still be real.
    idents = set(_IDENT.findall(blob))
    return numbers, idents


def verify(answer: str, facts: dict) -> list[str]:
    """Return the problems found. An empty list means every number and ID is supported by the facts."""
    numbers, idents = _allowed_tokens(facts)
    problems = []
    for ident in sorted(set(_IDENT.findall(answer))):
        if ident not in idents:
            problems.append(f"identifier {ident} is not in the retrieved records")
    for raw in _NUMBER.findall(answer):
        n = raw.replace(",", "").rstrip(".")
        if n and n not in numbers:
            problems.append(f"number {raw} is not in the computed results")
    return problems
