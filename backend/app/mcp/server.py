"""The Nexora MCP server.

The same server object is used two ways:

* in-process by the agent (mcp.Client(server) over an in-memory transport),
  with the caller's ToolContext set before the client connects;
* over Streamable HTTP at /mcp for external MCP clients, where
  BearerContextApp checks the Nexora access token on every request and sets
  the ToolContext from it.

Tool functions are thin: they hand their typed arguments to the gateway,
which validates, authorizes, runs and records the call.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

import uuid

import jwt
from pydantic import Field
from sqlalchemy import select

from mcp.server.mcpserver import MCPServer
from mcp_types import ToolAnnotations

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import get_sessionmaker
from app.mcp import gateway
from app.mcp.context import ToolContext, use_context

INSTRUCTIONS = (
    "Nexora exposes read-only lookups over an organization's approved business data. Records are normalized "
    "to the shared ontology (Customer, Order, Invoice) and every record carries its source system, dataset "
    "and source key. Join customers, orders and invoices on customer_id."
)

_READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def lookup_customers(
    customer_id: Annotated[str | None, Field(max_length=64, description="Exact customer ID, e.g. C-1001.")] = None,
    name: Annotated[str | None, Field(max_length=120, description="Part of the name or company.")] = None,
    limit: Annotated[int, Field(ge=1, le=500, description="Maximum customers to return.")] = 50,
) -> dict[str, Any]:
    """Retrieve customer records (Customer concept) from the customer database."""
    return gateway.call_tool("lookup_customers", _args(customer_id=customer_id, name=name, limit=limit))


def lookup_orders(
    customer_ids: Annotated[list[str], Field(min_length=1, max_length=100, description="Customer IDs.")],
    min_amount: Annotated[float | None, Field(ge=0, description="Minimum order amount.")] = None,
    ordered_from: Annotated[date | None, Field(description="Orders on or after this date.")] = None,
    ordered_to: Annotated[date | None, Field(description="Orders on or before this date.")] = None,
    limit: Annotated[int, Field(ge=1, le=500, description="Maximum orders to return.")] = 200,
) -> dict[str, Any]:
    """Retrieve order records (Order concept) for the given customers from the order store."""
    return gateway.call_tool("lookup_orders", _args(customer_ids=customer_ids, min_amount=min_amount,
                                                    ordered_from=ordered_from, ordered_to=ordered_to, limit=limit))


def lookup_invoices(
    customer_ids: Annotated[list[str], Field(min_length=1, max_length=100, description="Customer IDs.")],
    status: Annotated[Literal["any", "unpaid", "paid"], Field(description="Payment status filter.")] = "any",
    limit: Annotated[int, Field(ge=1, le=500, description="Maximum invoices to return.")] = 200,
) -> dict[str, Any]:
    """Retrieve invoice records (Invoice concept) for the given customers from the invoice service."""
    return gateway.call_tool("lookup_invoices", _args(customer_ids=customer_ids, status=status, limit=limit))


def _args(**kwargs) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in kwargs.items() if v is not None}


def build_server() -> MCPServer:
    server = MCPServer("nexora", title="Nexora data tools", version=get_settings().app_version,
                       instructions=INSTRUCTIONS)
    for fn in (lookup_customers, lookup_orders, lookup_invoices):
        spec = gateway.TOOLS[fn.__name__]
        server.add_tool(fn, name=spec.name, title=spec.title, description=spec.description,
                        annotations=_READ_ONLY, structured_output=True)
    return server


# -- Streamable HTTP transport -------------------------------------------------------------

class BearerContextApp:
    """ASGI wrapper: authenticate the Nexora bearer token, then run the MCP app in that user's context."""

    def __init__(self, app=None):
        self.app = app  # set when the application starts (see app.main lifespan)

    async def __call__(self, scope, receive, send):
        if self.app is None:
            body = b'{"error":{"code":"unavailable","message":"The MCP endpoint is not running."}}'
            await send({"type": "http.response.start", "status": 503,
                        "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": body})
            return
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ctx = _context_from_headers(dict(scope.get("headers") or []))
        if ctx is None:
            body = b'{"error":{"code":"unauthorized","message":"A valid Nexora access token is required."}}'
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return
        with use_context(ctx):
            await self.app(scope, receive, send)


def _context_from_headers(headers: dict[bytes, bytes]) -> ToolContext | None:
    auth = headers.get(b"authorization", b"").decode("latin-1")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        payload = decode_access_token(token.strip())
    except jwt.InvalidTokenError:
        return None
    db = get_sessionmaker()()
    try:
        user_id, org_id = uuid.UUID(str(payload.get("sub"))), uuid.UUID(str(payload.get("org")))
        user = db.scalar(select(User).where(User.id == user_id, User.organization_id == org_id))
        if user is None or not user.is_active:
            return None
        return ToolContext(org_id=user.organization_id, user_id=user.id, role=user.role,
                           actor_label=user.email, channel="mcp_http")
    except Exception:
        return None
    finally:
        db.close()
