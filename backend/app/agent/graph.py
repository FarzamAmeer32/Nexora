"""LangGraph orchestration for one agent run.

understand -> resolve_concepts -> check_permissions -> retrieve (MCP tools) -> analyze -> compose -> verify

Each node appends a step to the run trace. The model only plans (understand)
and phrases (compose); verify rejects any phrasing that is not supported by
the computed facts, in which case the deterministic template is used.
"""
from __future__ import annotations

import json
import operator
import time
from typing import Annotated, Any, TypedDict
import uuid

from langgraph.graph import END, START, StateGraph
from mcp import Client
from sqlalchemy import select

from app.agent import analysis, grounding
from app.agent.llm import LLMError, LLMProvider
from app.agent.plan import AgentPlan, rule_based_plan
from app.core.config import get_settings
from app.db.models import MappingStatus, OntologyConcept, Role, SemanticMapping
from app.db.session import get_sessionmaker
from app.mcp import gateway
from app.mcp.context import current_context
from app.mcp.server import build_server

TOOL_FOR = {"Customer": "lookup_customers", "Order": "lookup_orders", "Invoice": "lookup_invoices"}
BATCH = 100


class AgentState(TypedDict, total=False):
    question: str
    org_id: uuid.UUID
    role: Role
    default_currency: str
    preset_plan: dict | None          # set by workflows: skip the model and use these parameters
    plan: dict
    plan_source: str                  # llm | rules | workflow
    concepts: list[dict]
    blocked: str | None               # a reason the run cannot continue, shown to the user
    tool_results: dict[str, dict]
    tool_calls: list[dict]
    result: dict | None
    warnings: list[str]
    failures: list[str]
    answer: str
    answer_source: str
    steps: Annotated[list[dict], operator.add]


def _step(node: str, label: str, started: float, status: str = "done", detail: str | None = None, **extra) -> dict:
    return {"node": node, "label": label, "status": status, "detail": detail,
            "duration_ms": int((time.perf_counter() - started) * 1000), **extra}


def build_graph(llm: LLMProvider):
    settings = get_settings()

    def understand(state: AgentState) -> dict:
        t0 = time.perf_counter()
        if state.get("preset_plan"):
            plan = AgentPlan.model_validate(state["preset_plan"])
            return {"plan": plan.model_dump(), "plan_source": "workflow",
                    "steps": [_step("understand", "Used the workflow's saved parameters", t0, detail=plan.reasoning)]}
        db = get_sessionmaker()()
        try:
            vocab = {c.name: list(c.aliases) for c in db.scalars(
                select(OntologyConcept).where(OntologyConcept.organization_id == state["org_id"])).all()}
        finally:
            db.close()
        try:
            plan, source, note = llm.plan(state["question"], vocab), ("llm" if llm.name != "mock" else "rules"), None
        except LLMError as exc:
            plan, source, note = rule_based_plan(state["question"], vocab), "rules", f"{exc} Used the rule-based reader instead."
        warnings = [note] if note else []
        label = {"customer_screen": "Understood: screen customers", "customer_overview": "Understood: one customer's records",
                 "unsupported": "Understood: not a supported question"}[plan.intent]
        return {"plan": plan.model_dump(), "plan_source": source, "warnings": warnings,
                "steps": [_step("understand", label, t0, detail=plan.reasoning or None, plan_source=source)]}

    def resolve_concepts(state: AgentState) -> dict:
        t0 = time.perf_counter()
        plan = AgentPlan.model_validate(state["plan"])
        needed = list(dict.fromkeys(["Customer", *plan.concepts]))
        db = get_sessionmaker()()
        try:
            concepts = []
            for name in needed:
                c = db.scalar(select(OntologyConcept).where(OntologyConcept.organization_id == state["org_id"],
                                                            OntologyConcept.name == name))
                approved = [] if c is None else db.scalars(select(SemanticMapping).where(
                    SemanticMapping.concept_id == c.id, SemanticMapping.status == MappingStatus.approved)).all()
                datasets = sorted({m.dataset for m in approved})
                concepts.append({"name": name, "exists": c is not None, "datasets": datasets,
                                 "tool": TOOL_FOR[name]})
        finally:
            db.close()
        missing = [c["name"] for c in concepts if not c["datasets"]]
        blocked = None
        if missing:
            blocked = (f"I can't answer this yet: {', '.join(missing)} data has no approved mappings. "
                       "An administrator needs to approve those mappings in Ontology Studio, then ask again.")
        detail = ", ".join(f"{c['name']} ({', '.join(c['datasets']) or 'no approved source'})" for c in concepts)
        return {"concepts": concepts, "blocked": blocked,
                "steps": [_step("resolve_concepts", "Identified concepts and sources", t0,
                                status="blocked" if blocked else "done", detail=detail)]}

    def check_permissions(state: AgentState) -> dict:
        t0 = time.perf_counter()
        role = state["role"]
        ctx = current_context()
        allowed = {t["name"] for t in gateway.describe_tools(role, ctx.org_id if ctx else None) if t["permitted"]}
        denied = [c["tool"] for c in state["concepts"] if c["tool"] not in allowed]
        blocked = (f"Your role is not permitted to use: {', '.join(denied)}. "
                   "An administrator can change this under Tool governance.") if denied else None
        return {"blocked": blocked,
                "steps": [_step("check_permissions", "Checked tool permissions", t0,
                                status="blocked" if blocked else "done",
                                detail=f"{role.value}: " + ", ".join(c["tool"] for c in state["concepts"]))]}

    async def retrieve(state: AgentState) -> dict:
        plan = AgentPlan.model_validate(state["plan"])
        needed = {c["name"] for c in state["concepts"]}
        results: dict[str, dict] = {}
        calls: list[dict] = []
        steps: list[dict] = []

        async with Client(build_server(), mode="legacy") as client:
            async def call(name: str, args: dict) -> dict:
                t0 = time.perf_counter()
                res = await client.call_tool(name, args)
                env = res.structured_content if isinstance(res.structured_content, dict) else None
                if env is None:
                    text = res.content[0].text if res.content and hasattr(res.content[0], "text") else ""
                    try:
                        env = json.loads(text)
                    except ValueError:
                        env = {"ok": False, "error": {"code": "tool_error", "message": text or "Tool call failed."}}
                ok = bool(env.get("ok"))
                srcs = ", ".join(s["connector_name"] for s in env.get("sources", [])) or None
                calls.append({"tool": name, "arguments": args, "ok": ok, "count": env.get("count", 0),
                              "sources": env.get("sources", []), "error": env.get("error"),
                              "duration_ms": int((time.perf_counter() - t0) * 1000)})
                detail = (f"{env.get('count', 0)} record(s) from {srcs}" if ok else env["error"]["message"])
                steps.append(_step("retrieve", f"Called {name}", t0, status="done" if ok else "error",
                                   detail=detail, tool=name))
                return env

            def merge(envs: list[dict]) -> dict:
                if any(not e.get("ok") for e in envs):
                    return next(e for e in envs if not e.get("ok"))
                out = dict(envs[0])
                for key in ("records", "excluded", "failures", "notes"):
                    out[key] = [x for e in envs for x in e.get(key, [])]
                out["notes"] = list(dict.fromkeys(out["notes"]))
                out["excluded"] = list({x["source_key"]: x for x in out["excluded"]}.values())
                out["count"] = len(out["records"])
                out["truncated"] = any(e.get("truncated") for e in envs)
                return out

            if plan.intent == "customer_overview":
                args = {"customer_id": plan.customer_id} if plan.customer_id else {"name": plan.customer_name, "limit": 10}
            else:
                args = {"limit": settings.mcp_tool_max_limit}
            customers = await call("lookup_customers", args)
            results["Customer"] = customers
            ids = [r["customer_id"] for r in customers.get("records", [])] if customers.get("ok") else []
            if plan.intent == "customer_overview" and len(ids) != 1:
                ids = []  # ambiguous or not found: do not fetch anyone's orders or invoices
            batches = [ids[i:i + BATCH] for i in range(0, len(ids), BATCH)]
            if "Order" in needed and batches:
                results["Order"] = merge([await call("lookup_orders", {"customer_ids": b, "limit": 500}) for b in batches])
            if "Invoice" in needed and batches:
                status = "unpaid" if plan.intent == "customer_screen" and plan.require_unpaid else plan.invoice_status
                results["Invoice"] = merge([await call("lookup_invoices", {"customer_ids": b, "status": status, "limit": 500})
                                            for b in batches])

        failures, blocked = [], None
        for concept, env in results.items():
            if not env.get("ok"):
                blocked = f"I couldn't read {concept} data, so I can't answer reliably: {env['error']['message']}"
                break
            failures += [f["message"] for f in env.get("failures", [])]
        return {"tool_results": results, "tool_calls": calls, "failures": failures, "blocked": blocked, "steps": steps}

    def analyze(state: AgentState) -> dict:
        t0 = time.perf_counter()
        plan = AgentPlan.model_validate(state["plan"])
        r = state["tool_results"]
        fn = analysis.screen_customers if plan.intent == "customer_screen" else analysis.customer_overview
        result, warnings = fn(plan, r["Customer"], r.get("Order"), r.get("Invoice"),
                              unpaid_statuses=settings.unpaid_status_set,
                              default_currency=state.get("default_currency") or "PKR")
        if result["kind"] == "customer_screen":
            s = result["summary"]
            detail = (f"Joined {s['customers_evaluated']} customers, {s['orders_considered']} orders and "
                      f"{s['invoices_considered']} invoices on customer_id; {s['matched']} matched")
        else:
            detail = "Joined the customer's orders and invoices on customer_id"
        return {"result": result, "warnings": state.get("warnings", []) + warnings,
                "steps": [_step("analyze", "Correlated records and calculated totals", t0, detail=detail)]}

    def compose(state: AgentState) -> dict:
        t0 = time.perf_counter()
        plan = AgentPlan.model_validate(state["plan"])
        result, warnings, failures = state.get("result"), state.get("warnings", []), state.get("failures", [])
        template = grounding.template_answer(plan, result, warnings, failures, state.get("blocked"))
        answer, source, note = template, "template", None
        if not state.get("blocked") and plan.intent != "unsupported" and llm.name != "mock":
            facts = grounding.build_facts(plan, result, warnings, failures)
            try:
                written = llm.write_answer(state["question"], facts)
            except LLMError as exc:
                written, note = None, f"{exc} Showing the computed answer instead."
            if written:
                problems = grounding.verify(written, facts)
                if problems:
                    note = "The model's wording mentioned values not in the data (" + "; ".join(problems[:3]) + \
                           "), so the computed answer is shown instead."
                else:
                    answer, source = written, "llm"
        steps = [_step("compose", "Wrote the answer", t0, detail="model" if source == "llm" else "template")]
        steps.append(_step("verify", "Checked the answer against retrieved records", t0,
                           status="done" if not note else "warning", detail=note or "Every number and ID is supported"))
        return {"answer": answer, "answer_source": source,
                "warnings": warnings + ([note] if note else []), "steps": steps}

    def after_understand(state: AgentState) -> str:
        return "compose" if state["plan"]["intent"] == "unsupported" else "resolve_concepts"

    def unless_blocked(next_node: str):
        def route(state: AgentState) -> str:
            return "compose" if state.get("blocked") else next_node
        return route

    g = StateGraph(AgentState)
    g.add_node("understand", understand)
    g.add_node("resolve_concepts", resolve_concepts)
    g.add_node("check_permissions", check_permissions)
    g.add_node("retrieve", retrieve)
    g.add_node("analyze", analyze)
    g.add_node("compose", compose)
    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", after_understand, ["resolve_concepts", "compose"])
    g.add_conditional_edges("resolve_concepts", unless_blocked("check_permissions"), ["check_permissions", "compose"])
    g.add_conditional_edges("check_permissions", unless_blocked("retrieve"), ["retrieve", "compose"])
    g.add_conditional_edges("retrieve", unless_blocked("analyze"), ["analyze", "compose"])
    g.add_edge("analyze", "compose")
    g.add_edge("compose", END)
    return g.compile()


GRAPH_NODES: list[dict[str, Any]] = [
    {"id": "understand", "label": "Understand the question"},
    {"id": "resolve_concepts", "label": "Identify concepts and sources"},
    {"id": "check_permissions", "label": "Check tool permissions"},
    {"id": "retrieve", "label": "Call MCP tools"},
    {"id": "analyze", "label": "Correlate and calculate"},
    {"id": "compose", "label": "Write and verify the answer"},
]
