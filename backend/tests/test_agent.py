"""End-to-end tests for the v0.3 agent: MCP tools -> LangGraph -> grounded answer."""
import pytest
from sqlalchemy import select

from app.db.models import AgentRun, AuditEvent, ConnectorConfig, ConnectorStatus, Role, ToolInvocation
from app.db.session import get_sessionmaker
from app.integrations.base import ConnectorError
from app.mcp import gateway
from tests import conftest
from tests.agent_fixtures import AGENT_DATA, QUESTION
from tests.conftest import approve_all, login, setup_all_sources


@pytest.fixture
def agent_sources(monkeypatch, fake_sources):
    for k, v in AGENT_DATA.items():
        monkeypatch.setitem(conftest.FAKE_DATA, k, v)
    return fake_sources


@pytest.fixture
def ready(client, admin_headers, agent_sources):
    """All three sources connected and synced, every suggested mapping approved."""
    by_type = setup_all_sources(client, admin_headers)
    approve_all(client, admin_headers)
    return by_type


def ask(client, headers, question=QUESTION, conversation_id=None):
    body = {"question": question}
    if conversation_id:
        body["conversation_id"] = conversation_id
    r = client.post("/api/v1/agent/chat", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_business_question_is_answered_from_all_three_sources(client, admin_headers, ready):
    run = ask(client, admin_headers)["run"]
    rows = run["result"]["data"]["rows"]
    # Highest purchases first. C-1004 matches through 'c-1004 ' (case and spaces normalized by the approved mapping).
    assert [r["customer_id"] for r in rows] == ["C-1004", "C-1001", "C-1007"]
    by_id = {r["customer_id"]: r for r in rows}
    assert by_id["C-1004"]["total_purchases"] == 210000 and by_id["C-1004"]["order_count"] == 2
    assert by_id["C-1004"]["unpaid_invoice_count"] == 2 and by_id["C-1004"]["unpaid_amount"] == 210000
    assert sorted(by_id["C-1004"]["invoice_refs"]) == ["INV-9005", "INV-9006"]
    assert by_id["C-1001"]["total_purchases"] == 115000 and by_id["C-1001"]["invoice_refs"] == ["INV-9002"]
    assert by_id["C-1007"]["unpaid_invoice_count"] == 1  # partially paid still owes money
    assert set(by_id["C-1001"]["source_systems"]) == {"Customer database", "Order store", "Invoice service"}
    supporting = by_id["C-1001"]["supporting"]
    assert supporting["customer"]["source"]["dataset"] == "clients"
    assert {o["order_id"] for o in supporting["orders"]} == {"PO-5001", "PO-5002"}
    assert supporting["invoices"][0]["source"]["source_key"] == "INV-9002"

    summary = run["result"]["data"]["summary"]
    assert summary["customers_evaluated"] == 7 and summary["matched"] == 3
    # Answer text is grounded in the rows and names every match.
    for cid in ("C-1004", "C-1001", "C-1007"):
        assert cid in run["answer"]
    assert "Rs. 210,000" in run["answer"]
    assert run["answer_source"] == "template"  # mock LLM
    assert {s["connector_name"] for s in run["sources"]} == {"Customer database", "Order store", "Invoice service"}
    assert [s["node"] for s in run["steps"]][:3] == ["understand", "resolve_concepts", "check_permissions"]
    assert [t["tool_name"] for t in run["tool_invocations"]] == ["lookup_customers", "lookup_orders", "lookup_invoices"]
    assert all(t["status"] == "success" for t in run["tool_invocations"])


def test_edge_cases_are_reported_not_guessed(client, admin_headers, ready):
    run = ask(client, admin_headers)["run"]
    data = run["result"]["data"]
    ids = {r["customer_id"] for r in data["rows"]}
    assert "C-1006" not in ids   # high purchases, no invoices at all
    assert "C-1003" not in ids   # unpaid invoice, purchases below the threshold
    assert "C-1009" not in ids   # unpaid invoice, no orders
    assert "C-9999" not in ids   # orders and invoices for a customer who is not in the customer database
    # C-1002 passes on purchases, but its only unpaid invoice failed validation: flagged, not included or dropped silently.
    review = {n["customer_id"]: n["reason"] for n in data["needs_review"]}
    assert set(review) == {"C-1002", "C-1003"}
    assert "INV-9012" in review["C-1002"]
    # C-1003 is below the threshold, but one of its orders has no usable amount, so the total may be understated.
    assert "PO-5013" in review["C-1003"] and "understated" in review["C-1003"]
    assert run["status"] == "partial"
    assert any("C-1002" in w for w in run["warnings"])
    assert any("no customer reference" in w for w in run["warnings"])
    excluded = {e["source_key"] for e in data["excluded_records"]}
    assert "INV-9012" in excluded and "o10" in excluded


def test_run_and_every_tool_call_are_recorded(client, admin_headers, ready):
    run = ask(client, admin_headers)["run"]
    db = get_sessionmaker()()
    try:
        stored = db.get(AgentRun, __import__("uuid").UUID(run["id"]))
        assert stored.status.value == "partial" and stored.duration_ms is not None
        invocations = db.scalars(select(ToolInvocation).where(ToolInvocation.run_id == stored.id)).all()
        assert len(invocations) == 3 and all(i.channel == "agent" for i in invocations)
        events = db.scalars(select(AuditEvent).where(AuditEvent.run_id == run["id"])).all()
        actions = sorted(e.action for e in events)
        assert actions == ["agent.run", "mcp.tool_call", "mcp.tool_call", "mcp.tool_call"]
        agent_event = next(e for e in events if e.action == "agent.run")
        assert agent_event.details["question"] == QUESTION
        assert set(agent_event.details["sources"]) == {"Customer database", "Order store", "Invoice service"}
        blob = repr([e.details for e in events])
        for secret in ("pg-secret-value", "mongo-secret-value", "rest-secret-value"):
            assert secret not in blob
    finally:
        db.close()


def test_conversation_history(client, admin_headers, ready):
    first = ask(client, admin_headers)
    conv_id = first["conversation"]["id"]
    second = ask(client, admin_headers, "Show the orders and invoices for C-1004", conv_id)
    assert second["conversation"]["id"] == conv_id and second["conversation"]["run_count"] == 2
    overview = second["run"]["result"]["data"]
    assert overview["customer"]["customer_id"] == "C-1004"
    assert {o["order_id"] for o in overview["orders"]} == {"PO-5006", "PO-5007"}
    assert overview["totals"]["total_purchases"] == 210000
    detail = client.get(f"/api/v1/agent/conversations/{conv_id}", headers=admin_headers).json()
    assert [r["question"] for r in detail["runs"]] == [QUESTION, "Show the orders and invoices for C-1004"]
    convs = client.get("/api/v1/agent/conversations", headers=admin_headers).json()
    assert convs[0]["id"] == conv_id


def test_unsupported_question_calls_no_tools(client, admin_headers, ready):
    run = ask(client, admin_headers, "Write me a poem about the sea")["run"]
    assert run["intent"]["intent"] == "unsupported"
    assert run["tool_invocations"] == [] and run["status"] == "succeeded"
    assert "customers" in run["answer"]


def test_unapproved_mappings_block_the_agent(client, admin_headers, agent_sources):
    setup_all_sources(client, admin_headers)  # discovered and synced, but nothing approved
    run = ask(client, admin_headers)["run"]
    assert run["status"] == "failed"
    assert "approve" in run["answer"].lower()
    assert run["tool_invocations"] == []


def test_rejected_customer_mapping_is_not_used(client, admin_headers, ready):
    # Revoke the approved mapping that links orders to customers. Orders can no longer be attributed,
    # so the agent must not attribute them by any other means.
    m = next(m for m in client.get("/api/v1/mappings?status=approved", headers=admin_headers).json()
             if m["dataset"] == "purchases" and m["property_name"] == "customer_id")
    assert client.post(f"/api/v1/mappings/{m['id']}/reject", json={}, headers=admin_headers).status_code == 200
    run = ask(client, admin_headers)["run"]
    assert run["result"]["data"]["rows"] == []
    assert run["result"]["data"]["summary"]["orders_considered"] == 0


def test_unavailable_connector(client, admin_headers, ready):
    db = get_sessionmaker()()
    c = db.scalar(select(ConnectorConfig).where(ConnectorConfig.name == "Invoice service"))
    c.status = ConnectorStatus.failed
    db.commit()
    db.close()
    run = ask(client, admin_headers)["run"]
    assert run["status"] == "failed"
    assert "Invoice service is not connected" in run["answer"]
    assert run["result"]["data"] is None  # no partial answer that would look complete


def test_source_error_during_run(client, admin_headers, ready, agent_sources):
    agent_sources.fail_with = ConnectorError("Connection refused by host.", kind="unreachable")
    run = ask(client, admin_headers)["run"]
    assert run["status"] == "failed"
    assert "Connection refused" in run["answer"]
    assert run["tool_invocations"][0]["status"] == "error"


def test_tool_role_restriction_is_enforced(client, manager_headers, ready, monkeypatch):
    spec = gateway.TOOLS["lookup_invoices"]
    monkeypatch.setitem(gateway.TOOLS, "lookup_invoices",
                        spec.__class__(**{**spec.__dict__, "allowed_roles": frozenset({Role.admin})}))
    run = ask(client, manager_headers)["run"]
    assert run["status"] == "failed"
    assert "not permitted" in run["answer"]
    assert run["tool_invocations"] == []
    tools = {t["name"]: t for t in client.get("/api/v1/mcp/tools", headers=manager_headers).json()}
    assert tools["lookup_invoices"]["permitted"] is False and tools["lookup_customers"]["permitted"] is True


def test_manager_can_ask_and_sees_only_own_runs(client, admin_headers, manager_headers, ready):
    ask(client, admin_headers)
    mine = ask(client, manager_headers)["run"]
    assert mine["status"] == "partial"
    manager_runs = client.get("/api/v1/agent/runs", headers=manager_headers).json()
    assert [r["id"] for r in manager_runs] == [mine["id"]]
    assert len(client.get("/api/v1/agent/runs", headers=admin_headers).json()) == 2


def test_runs_are_tenant_scoped(client, admin_headers, other_headers, ready):
    first = ask(client, admin_headers)
    assert client.get(f"/api/v1/agent/runs/{first['run']['id']}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/agent/conversations/{first['conversation']['id']}",
                      headers=other_headers).status_code == 404
    # The other organization has no ontology or mappings, so its agent cannot reach this organization's data.
    other_run = ask(client, other_headers)["run"]
    assert other_run["status"] == "failed" and other_run["tool_invocations"] == []
    r = client.post("/api/v1/agent/chat", json={"question": "hi", "conversation_id": first["conversation"]["id"]},
                    headers=other_headers)
    assert r.status_code == 404


def test_dashboard_shows_agent_runs(client, admin_headers, ready):
    run = ask(client, admin_headers)["run"]
    body = client.get("/api/v1/dashboard/summary", headers=admin_headers).json()
    assert body["recent_agent_runs"]["items"][0]["id"] == run["id"]
    assert body["recent_agent_runs"]["items"][0]["matched"] == 3


def test_agent_settings_never_expose_the_key(client, admin_headers, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setenv("LLM_API_KEY", "xai-super-secret-key")
    get_settings.cache_clear()
    try:
        r = client.get("/api/v1/agent/settings", headers=admin_headers)
        assert r.status_code == 200
        assert "xai-super-secret-key" not in r.text
        assert r.json()["llm"]["api_key_configured"] is True
        assert [n["id"] for n in r.json()["graph"]][0] == "understand"
    finally:
        get_settings.cache_clear()
