"""MCP server, gateway and tools: validation, permissions, limits, recording and the HTTP transport."""
import asyncio

from mcp import Client
from sqlalchemy import select

from app.db.models import Organization, Role, ToolInvocation, User
from app.db.session import get_sessionmaker
from app.mcp import gateway
from app.mcp.context import ToolContext, use_context
from app.mcp.server import build_server
from tests.test_agent import agent_sources, ready  # noqa: F401  (fixtures)

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
               "MCP-Protocol-Version": "2025-06-18"}


def _ctx(role=Role.manager, run_id=None) -> ToolContext:
    db = get_sessionmaker()()
    try:
        org = db.scalar(select(Organization).where(Organization.slug == "nexora-demo"))
        user = db.scalar(select(User).where(User.organization_id == org.id, User.role == role))
        return ToolContext(org_id=org.id, user_id=user.id, role=role, actor_label=user.email, run_id=run_id)
    finally:
        db.close()


def _invocations():
    db = get_sessionmaker()()
    try:
        return db.scalars(select(ToolInvocation).order_by(ToolInvocation.created_at)).all()
    finally:
        db.close()


def test_exactly_three_read_only_tools():
    async def go():
        async with Client(build_server(), mode="legacy") as client:
            return (await client.list_tools()).tools
    tools = asyncio.run(go())
    assert sorted(t.name for t in tools) == ["lookup_customers", "lookup_invoices", "lookup_orders"]
    for t in tools:
        assert t.annotations.read_only_hint is True and t.annotations.destructive_hint is False
        props = set(t.input_schema["properties"])
        assert not props & {"sql", "query", "url", "path", "table", "collection"}


def test_tools_return_normalized_records_with_sources(ready):
    with use_context(_ctx()):
        out = gateway.call_tool("lookup_customers", {"customer_id": " c-1004 "})
    assert out["ok"] is True and out["count"] == 1
    rec = out["records"][0]
    assert rec["customer_id"] == "C-1004" and rec["name"] == "Mehwish Iqbal"
    assert rec["source"]["connector_name"] == "Customer database" and rec["source"]["source_key"] == "C-1004"
    assert out["sources"][0]["dataset"] == "clients"

    with use_context(_ctx()):
        orders = gateway.call_tool("lookup_orders", {"customer_ids": ["C-1004"], "min_amount": 100000})
        unpaid = gateway.call_tool("lookup_invoices", {"customer_ids": ["C-1001", "C-1004"], "status": "unpaid"})
    assert [o["order_id"] for o in orders["records"]] == ["PO-5007"]
    assert sorted(i["invoice_id"] for i in unpaid["records"]) == ["INV-9002", "INV-9005", "INV-9006"]


def test_limits_are_respected(ready):
    with use_context(_ctx()):
        out = gateway.call_tool("lookup_customers", {"limit": 2})
    assert out["count"] == 2 and out["total_matched"] == 7 and out["truncated"] is True


def test_invalid_arguments_are_rejected_and_recorded(ready):
    with use_context(_ctx()):
        empty = gateway.call_tool("lookup_orders", {"customer_ids": []})
        too_big = gateway.call_tool("lookup_customers", {"limit": 100000})
        injected = gateway.call_tool("lookup_customers", {"sql": "select * from users"})
    for out in (empty, too_big, injected):
        assert out["ok"] is False and out["error"]["code"] == "invalid_arguments"
    assert [i.status for i in _invocations()] == ["error", "error", "error"]


def test_unknown_tool_and_forbidden_role_are_denied(ready, monkeypatch):
    with use_context(_ctx()):
        out = gateway.call_tool("run_sql", {"query": "drop table users"})
    assert out["error"]["code"] == "unknown_tool"
    spec = gateway.TOOLS["lookup_orders"]
    monkeypatch.setitem(gateway.TOOLS, "lookup_orders",
                        spec.__class__(**{**spec.__dict__, "allowed_roles": frozenset({Role.admin})}))
    with use_context(_ctx(Role.manager)):
        out = gateway.call_tool("lookup_orders", {"customer_ids": ["C-1001"]})
    assert out["error"]["code"] == "forbidden"
    assert [(i.tool_name, i.status, i.error_code) for i in _invocations()] == [
        ("run_sql", "denied", "unknown_tool"), ("lookup_orders", "denied", "forbidden")]


def test_calls_need_a_caller():
    import pytest
    with pytest.raises(gateway.ToolDenied):
        gateway.call_tool("lookup_customers", {})


def test_tools_only_read_the_callers_organization(client, ready, other_headers):
    db = get_sessionmaker()()
    other = db.scalar(select(User).where(User.email == "someone@other.local"))
    ctx = ToolContext(org_id=other.organization_id, user_id=other.id, role=other.role, actor_label=other.email)
    db.close()
    with use_context(ctx):
        out = gateway.call_tool("lookup_customers", {})
    assert out["ok"] is False and out["error"]["code"] == "concept_missing"


def test_mcp_http_requires_a_token(client):
    with client:
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                        headers=MCP_HEADERS)
        assert r.status_code == 401
        r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                        headers={**MCP_HEADERS, "Authorization": "Bearer not-a-token"})
        assert r.status_code == 401


def test_mcp_http_lists_and_calls_tools_as_the_token_user(client, manager_headers, ready):
    h = {**MCP_HEADERS, **manager_headers}
    with client:
        listed = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, headers=h)
        assert listed.status_code == 200
        assert len(listed.json()["result"]["tools"]) == 3
        called = client.post("/mcp", headers=h, json={
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "lookup_invoices", "arguments": {"customer_ids": ["C-1004"], "status": "unpaid"}}})
    result = called.json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["count"] == 2
    inv = _invocations()[-1]
    assert inv.channel == "mcp_http" and inv.actor_label == "manager@nexora.local" and inv.run_id is None
