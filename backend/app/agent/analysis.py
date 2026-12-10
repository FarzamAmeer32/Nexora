"""Deterministic correlation and calculation over tool results.

Customers, orders and invoices are joined only on the canonical customer_id
produced by approved mappings. Nothing is matched by name or guessed: an
order whose customer reference does not resolve to a retrieved customer is
reported, not attached. Every total here is computed from retrieved records.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from app.agent.plan import AgentPlan


def money(amount: float | int | Decimal | None, currency: str | None) -> str:
    if amount is None:
        return "unknown"
    value = Decimal(str(amount))
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if value != value.to_integral_value() else f"{int(value):,}"
    cur = (currency or "").upper()
    return f"Rs. {text}" if cur in ("PKR", "") else f"{cur} {text}"


def _num(v) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def _src(rec: dict) -> dict:
    s = rec.get("source") or {}
    return {"connector_name": s.get("connector_name"), "connector_type": s.get("connector_type"),
            "dataset": s.get("dataset"), "source_key": s.get("source_key")}


def _by_customer(records: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        out[r.get("customer_id")].append(r)
    return out


def _excluded_by_customer(envelope: dict | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for e in (envelope or {}).get("excluded", []):
        cid = e.get("refs", {}).get("customer_id")
        if cid:
            out[cid].append(e)
    return out


def _excluded_label(e: dict) -> str:
    refs = e.get("refs", {})
    ident = next((v for k, v in refs.items() if k.endswith("_id") and k != "customer_id"), None) or e["source_key"]
    status = f", status {refs['status']}" if refs.get("status") else ""
    who = f" for {refs['customer_id']}" if refs.get("customer_id") else ""
    reason = e["reasons"][0] if e.get("reasons") else "failed validation"
    return f"{ident}{who}{status} ({e['connector_name']}) was left out: {reason}"


def screen_customers(plan: AgentPlan, customers: dict, orders: dict | None, invoices: dict | None,
                     *, unpaid_statuses: set[str], default_currency: str) -> tuple[dict, list[str]]:
    currency = (plan.currency or default_currency or "PKR").upper()
    warnings: list[str] = []
    cust_records = customers.get("records", [])
    orders_by = _by_customer((orders or {}).get("records", []))
    invoices_by = _by_customer((invoices or {}).get("records", []))
    ex_orders = _excluded_by_customer(orders)
    ex_invoices = _excluded_by_customer(invoices)
    threshold = Decimal(str(plan.purchase_threshold)) if plan.purchase_threshold is not None else None

    rows, needs_review = [], []
    above = with_unpaid = 0
    for c in cust_records:
        cid = c.get("customer_id")
        c_orders = orders_by.get(cid, [])
        counted, skipped_currency = [], []
        for o in c_orders:
            oc = (o.get("currency") or "").upper()
            (skipped_currency if oc and oc != currency else counted).append(o)
        if skipped_currency:
            warnings.append(f"{len(skipped_currency)} order(s) for {cid} are in another currency and were not "
                            f"added to the {currency} total.")
        total = sum((_num(o.get("amount")) for o in counted), Decimal(0))
        c_invoices = invoices_by.get(cid, [])
        unpaid = [i for i in c_invoices if str(i.get("status") or "").strip().lower() in unpaid_statuses]
        unpaid_amount = sum((_num(i.get("amount")) for i in unpaid), Decimal(0))

        passes_threshold = threshold is None or (total > threshold if plan.comparison == "gt" else total >= threshold)
        above += passes_threshold and threshold is not None
        with_unpaid += bool(unpaid)
        passes_unpaid = not plan.require_unpaid or bool(unpaid)

        # Records we had to leave out could change this customer's result: say so instead of guessing.
        doubtful_orders = ex_orders.get(cid, [])
        doubtful_unpaid = [e for e in ex_invoices.get(cid, [])
                           if str(e["refs"].get("status") or "").lower() in unpaid_statuses or not e["refs"].get("status")]
        if passes_threshold and not passes_unpaid and plan.require_unpaid and doubtful_unpaid:
            needs_review.append({"customer_id": cid, "customer_name": c.get("name"),
                                 "reason": "Purchases pass the threshold, and an invoice marked unpaid was left out "
                                           "because it failed validation: " + "; ".join(_excluded_label(e) for e in doubtful_unpaid)})
        elif threshold is not None and not passes_threshold and passes_unpaid and doubtful_orders:
            needs_review.append({"customer_id": cid, "customer_name": c.get("name"),
                                 "reason": "Some orders were left out because they failed validation, so the purchase "
                                           "total may be understated: " + "; ".join(_excluded_label(e) for e in doubtful_orders)})
        if not (passes_threshold and passes_unpaid):
            continue
        systems = sorted({s for s in [(c.get("source") or {}).get("connector_name")]
                          + [(r.get("source") or {}).get("connector_name") for r in counted + unpaid] if s})
        rows.append({
            "customer_id": cid, "customer_name": c.get("name"), "company": c.get("company"),
            "total_purchases": float(total), "total_purchases_display": money(total, currency),
            "order_count": len(counted),
            "unpaid_invoice_count": len(unpaid), "unpaid_amount": float(unpaid_amount),
            "unpaid_amount_display": money(unpaid_amount, currency),
            "invoice_refs": [i.get("invoice_id") for i in unpaid],
            "source_systems": systems,
            "supporting": {
                "customer": {**{k: v for k, v in c.items() if k != "source"}, "source": _src(c)},
                "orders": [{**{k: v for k, v in o.items() if k != "source"}, "source": _src(o)} for o in counted],
                "invoices": [{**{k: v for k, v in i.items() if k != "source"}, "source": _src(i)} for i in unpaid],
            },
        })
    rows.sort(key=lambda r: (-r["total_purchases"], r["customer_id"] or ""))

    excluded = []
    for env in (customers, orders, invoices):
        for e in (env or {}).get("excluded", []):
            excluded.append({**e, "label": _excluded_label(e)})
    bad_customers = (customers or {}).get("excluded", [])
    if bad_customers:
        warnings.append(f"{len(bad_customers)} customer record(s) failed validation and were not evaluated: "
                        + "; ".join(_excluded_label(e) for e in bad_customers[:5]))
    for note in (orders or {}).get("notes", []):
        if "no customer reference" in note:
            warnings.append(note)
    for item in needs_review:
        warnings.append(f"{item['customer_name'] or item['customer_id']} ({item['customer_id']}) needs review. {item['reason']}")
    if customers.get("truncated") or (orders or {}).get("truncated") or (invoices or {}).get("truncated"):
        warnings.append("Some sources returned more records than the configured limit, so results may be incomplete.")

    criteria_parts = []
    if threshold is not None:
        criteria_parts.append(f"purchased {'more than' if plan.comparison == 'gt' else 'at least'} {money(threshold, currency)}")
    if plan.require_unpaid:
        criteria_parts.append("have at least one unpaid invoice")
    result = {
        "kind": "customer_screen",
        "criteria": {"purchase_threshold": float(threshold) if threshold is not None else None,
                     "purchase_threshold_display": money(threshold, currency) if threshold is not None else None,
                     "comparison": plan.comparison, "currency": currency, "require_unpaid": plan.require_unpaid,
                     "unpaid_statuses": sorted(unpaid_statuses), "description": " and ".join(criteria_parts)},
        "rows": rows,
        "summary": {"customers_evaluated": len(cust_records), "above_threshold": above if threshold is not None else None,
                    "with_unpaid_invoices": with_unpaid if invoices is not None else None, "matched": len(rows),
                    "orders_considered": len((orders or {}).get("records", [])),
                    "invoices_considered": len((invoices or {}).get("records", []))},
        "needs_review": needs_review,
        "excluded_records": excluded,
    }
    return result, warnings


def customer_overview(plan: AgentPlan, customers: dict, orders: dict | None, invoices: dict | None,
                      *, unpaid_statuses: set[str], default_currency: str) -> tuple[dict, list[str]]:
    currency = (plan.currency or default_currency or "PKR").upper()
    found = customers.get("records", [])
    warnings: list[str] = []
    if len(found) != 1:
        return {"kind": "customer_overview", "customer": None,
                "candidates": [{"customer_id": c.get("customer_id"), "customer_name": c.get("name"),
                                "company": c.get("company"), "source": _src(c)} for c in found[:10]],
                "orders": [], "invoices": [], "totals": None, "excluded_records": []}, warnings
    c = found[0]
    o_list = (orders or {}).get("records", [])
    i_list = (invoices or {}).get("records", [])
    unpaid = [i for i in i_list if str(i.get("status") or "").lower() in unpaid_statuses]
    total = sum((_num(o.get("amount")) for o in o_list if not o.get("currency") or o["currency"].upper() == currency),
                Decimal(0))
    unpaid_amount = sum((_num(i.get("amount")) for i in unpaid), Decimal(0))
    excluded = [{**e, "label": _excluded_label(e)} for env in (customers, orders, invoices)
                for e in (env or {}).get("excluded", [])]
    warnings += [e["label"] for e in excluded]
    strip = lambda r: {**{k: v for k, v in r.items() if k != "source"}, "source": _src(r)}  # noqa: E731
    return {
        "kind": "customer_overview",
        "customer": strip(c), "candidates": [],
        "orders": [strip(o) for o in o_list], "invoices": [strip(i) for i in i_list],
        "totals": {"order_count": len(o_list) if orders is not None else None,
                   "total_purchases": float(total) if orders is not None else None,
                   "total_purchases_display": money(total, currency) if orders is not None else None,
                   "invoice_count": len(i_list) if invoices is not None else None,
                   "unpaid_invoice_count": len(unpaid) if invoices is not None else None,
                   "unpaid_amount_display": money(unpaid_amount, currency) if invoices is not None else None},
        "excluded_records": excluded,
    }, warnings
