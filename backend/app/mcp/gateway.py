"""MCP gateway: the only way the agent (or an external MCP client) reaches data.

It registers the approved tools, describes them, validates every call against
the tool's typed input, enforces role permissions and per-run budgets, runs
the tool in the caller's organization, and records each call (success, error
or denial) as a ToolInvocation and an audit event.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import logging
import time

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Role, ToolInvocation
from app.db.session import get_sessionmaker
from app.mcp import tools
from app.mcp.context import ToolContext, current_context
from app.mcp.retrieval import RetrievalError
from app.modules.audit.service import record_event

log = logging.getLogger("nexora.mcp")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    concept: str
    source_hint: str
    input_model: type[BaseModel]
    handler: Callable[[Session, ToolContext, BaseModel], dict]
    allowed_roles: frozenset[Role]
    read_only: bool = True


TOOLS: dict[str, ToolSpec] = {
    spec.name: spec for spec in (
        ToolSpec(
            name="lookup_customers", title="Look up customers", concept="Customer", source_hint="PostgreSQL",
            description=("Retrieve customer records from the customer database, normalized to the Customer "
                         "concept. Filter by exact customer ID or by part of the name or company."),
            input_model=tools.LookupCustomersInput, handler=tools.lookup_customers,
            allowed_roles=frozenset({Role.admin, Role.manager}),
        ),
        ToolSpec(
            name="lookup_orders", title="Look up orders", concept="Order", source_hint="MongoDB",
            description=("Retrieve order records for one or more customer IDs from the order store, normalized "
                         "to the Order concept. Optional filters: minimum amount and order date range."),
            input_model=tools.LookupOrdersInput, handler=tools.lookup_orders,
            allowed_roles=frozenset({Role.admin, Role.manager}),
        ),
        ToolSpec(
            name="lookup_invoices", title="Look up invoices", concept="Invoice", source_hint="REST API",
            description=("Retrieve invoice records for one or more customer IDs from the invoice service, "
                         "normalized to the Invoice concept. Filter by payment status: any, unpaid or paid."),
            input_model=tools.LookupInvoicesInput, handler=tools.lookup_invoices,
            allowed_roles=frozenset({Role.admin, Role.manager}),
        ),
    )
}


class ToolDenied(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def describe_tools(role: Role | None = None) -> list[dict]:
    return [{
        "name": s.name, "title": s.title, "description": s.description, "concept": s.concept,
        "source_hint": s.source_hint, "read_only": s.read_only,
        "allowed_roles": sorted(r.value for r in s.allowed_roles),
        "permitted": role is None or role in s.allowed_roles,
        "input_schema": s.input_model.model_json_schema(),
        "max_limit": get_settings().mcp_tool_max_limit,
    } for s in TOOLS.values()]


def _error(name: str, code: str, message: str, **extra) -> dict:
    return {"ok": False, "tool": name, "error": {"code": code, "message": message}, **extra}


def _record(db: Session, ctx: ToolContext, name: str, arguments: dict, status: str, started: float, *,
            code: str | None = None, message: str | None = None, result: dict | None = None) -> None:
    duration = int((time.perf_counter() - started) * 1000)
    sources = [{k: s.get(k) for k in ("connector_id", "connector_name", "connector_type", "dataset", "fetched",
                                       "used", "excluded")} for s in (result or {}).get("sources", [])]
    safe_args = arguments if isinstance(arguments, dict) else {}
    db.add(ToolInvocation(
        organization_id=ctx.org_id, run_id=ctx.run_id, user_id=ctx.user_id, actor_label=ctx.actor_label,
        channel=ctx.channel, tool_name=name[:80], arguments=safe_args, status=status, error_code=code,
        error_message=message, record_count=(result or {}).get("count", 0), sources=sources, duration_ms=duration))
    record_event(db, org_id=ctx.org_id, actor_user_id=ctx.user_id, actor_label=ctx.actor_label,
                 action="mcp.tool_call", target_type="tool", target_id=name[:80], status=status,
                 run_id=str(ctx.run_id) if ctx.run_id else None, tool_name=name[:80], duration_ms=duration,
                 details={"channel": ctx.channel, "arguments": safe_args, "record_count": (result or {}).get("count", 0),
                          "sources": [s["connector_name"] for s in sources], "error_code": code},
                 commit=False)
    db.commit()


def call_tool(name: str, arguments: dict | None, ctx: ToolContext | None = None) -> dict:
    """Validate, authorize, run and record one tool call. Always returns a JSON-able envelope."""
    ctx = ctx or current_context()
    if ctx is None:
        raise ToolDenied("unauthenticated", "Tool calls need an authenticated caller.")
    arguments = arguments or {}
    started = time.perf_counter()
    db = get_sessionmaker()()
    try:
        spec = TOOLS.get(name)
        if spec is None:
            _record(db, ctx, name, arguments, "denied", started, code="unknown_tool",
                    message="This tool is not registered with the gateway.")
            return _error(name, "unknown_tool", f"'{name}' is not an approved tool.")
        if ctx.role not in spec.allowed_roles:
            _record(db, ctx, name, arguments, "denied", started, code="forbidden", message="Role not permitted.")
            return _error(name, "forbidden", f"Your role ({ctx.role.value}) is not permitted to use {name}.")
        if ctx.run_id is not None:
            used = db.scalar(select(func.count()).select_from(ToolInvocation)
                             .where(ToolInvocation.run_id == ctx.run_id)) or 0
            if used >= get_settings().agent_max_tool_calls:
                _record(db, ctx, name, arguments, "denied", started, code="budget_exceeded",
                        message="Too many tool calls in one run.")
                return _error(name, "budget_exceeded", "This run reached its tool-call limit.")
        try:
            args = spec.input_model.model_validate(arguments)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}"
                                 for e in exc.errors()[:5])
            _record(db, ctx, name, arguments, "error", started, code="invalid_arguments", message=problems)
            return _error(name, "invalid_arguments", f"Invalid arguments for {name}: {problems}")
        try:
            result = spec.handler(db, ctx, args)
        except RetrievalError as exc:
            _record(db, ctx, name, arguments, "error", started, code=exc.code, message=exc.message)
            return _error(name, exc.code, exc.message, failures=exc.failures)
        status = "success"
        _record(db, ctx, name, args.model_dump(mode="json"), status, started, result=result)
        return {"ok": True, "tool": name, "arguments": args.model_dump(mode="json"), **result}
    except Exception:
        log.exception("Tool %s failed", name)
        db.rollback()
        try:
            _record(db, ctx, name, arguments, "error", started, code="internal_error", message="Unexpected error.")
        except Exception:  # pragma: no cover - recording must never mask the original failure
            db.rollback()
        return _error(name, "internal_error", f"{name} failed unexpectedly. The error was logged.")
    finally:
        db.close()
