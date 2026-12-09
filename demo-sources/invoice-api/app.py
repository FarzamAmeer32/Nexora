"""Demo invoice service. Local development data only.

A small read-only REST API that stands in for an external billing system.
It requires an API key in the X-API-Key header and returns paginated JSON:

    GET /api/invoices?page=1&page_size=5
    -> {"data": [...], "page": 1, "page_size": 5, "total": 12, "total_pages": 3}
"""
import hmac
import json
import math
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query

API_KEY = os.environ.get("INVOICE_API_KEY", "")
INVOICES: list[dict] = json.loads((Path(__file__).parent / "invoices.json").read_text())

app = FastAPI(title="Demo Invoice API", version="1.0.0", docs_url=None, redoc_url=None)


def require_key(x_api_key: str | None = Header(default=None)) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="INVOICE_API_KEY is not set on the server.")
    if not x_api_key or not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/invoices", dependencies=[Depends(require_key)])
def list_invoices(
    page: int = Query(1, ge=1),
    page_size: int = Query(5, ge=1, le=100),
    status: str | None = None,
    account_holder_id: str | None = Query(default=None, alias="accountHolderId"),
) -> dict:
    rows = [
        r for r in INVOICES
        if (status is None or r.get("status") == status)
        and (account_holder_id is None or r.get("accountHolderId") == account_holder_id)
    ]
    total_pages = max(1, math.ceil(len(rows) / page_size))
    start = (page - 1) * page_size
    return {"data": rows[start:start + page_size], "page": page, "page_size": page_size,
            "total": len(rows), "total_pages": total_pages}


@app.get("/api/invoices/{invoice_number}", dependencies=[Depends(require_key)])
def get_invoice(invoice_number: str) -> dict:
    for r in INVOICES:
        if r["invoiceNumber"] == invoice_number:
            return r
    raise HTTPException(status_code=404, detail="Invoice not found.")
