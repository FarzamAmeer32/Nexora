"""Run the agent graph for one user and record everything about the run."""
from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy.orm import Session

from app.agent.graph import build_graph
from app.agent.llm import LLMError, get_provider
from app.core.deps import CurrentUser
from app.db.base import utcnow
from app.db.models import AgentRun, Conversation, Organization, RunStatus, Workflow
from app.mcp.context import ToolContext, use_context
from app.modules.audit.service import record_event

log = logging.getLogger("nexora.agent")


def _sources(tool_calls: list[dict]) -> list[dict]:
    seen: dict[tuple, dict] = {}
    for call in tool_calls:
        for s in call.get("sources", []):
            key = (s.get("connector_id"), s.get("dataset"))
            entry = seen.setdefault(key, {"connector_id": s.get("connector_id"), "connector_name": s.get("connector_name"),
                                          "connector_type": s.get("connector_type"), "dataset": s.get("dataset"),
                                          "schema_version": s.get("schema_version"), "tools": [], "records_used": 0})
            if call["tool"] not in entry["tools"]:
                entry["tools"].append(call["tool"])
            entry["records_used"] = max(entry["records_used"], s.get("used", 0))
    return list(seen.values())


def _status(final: dict) -> RunStatus:
    if final.get("plan", {}).get("intent") == "unsupported":
        return RunStatus.succeeded
    if final.get("blocked"):
        return RunStatus.failed
    result = final.get("result") or {}
    if final.get("failures") or result.get("needs_review"):
        return RunStatus.partial
    return RunStatus.succeeded


def run_agent(db: Session, user: CurrentUser, question: str, *, conversation: Conversation | None = None,
              workflow: Workflow | None = None, preset_plan: dict | None = None, trigger: str = "chat") -> AgentRun:
    started = time.perf_counter()
    try:
        llm, llm_error = get_provider(), None
    except LLMError as exc:
        llm, llm_error = None, str(exc)
    org = db.get(Organization, user.org_id)
    run = AgentRun(organization_id=user.org_id, user_id=user.id, actor_label=user.email,
                   conversation_id=conversation.id if conversation else None,
                   workflow_id=workflow.id if workflow else None, trigger=trigger, question=question,
                   status=RunStatus.running, llm_provider=llm.name if llm else "unconfigured",
                   llm_model=llm.model if llm else "-")
    db.add(run)
    db.commit()

    final: dict = {}
    if llm is None:
        run.status, run.error = RunStatus.failed, llm_error
        run.answer = f"The AI agent is not configured correctly: {llm_error}"
        run.answer_source = "template"
    else:
        state = {"question": question, "org_id": user.org_id, "role": user.role,
                 "default_currency": (org.settings or {}).get("currency", "PKR") if org else "PKR",
                 "preset_plan": preset_plan, "steps": [], "warnings": []}
        ctx = ToolContext(org_id=user.org_id, user_id=user.id, role=user.role, actor_label=user.email,
                          run_id=run.id, channel="agent")
        try:
            with use_context(ctx):
                final = asyncio.run(build_graph(llm).ainvoke(state))
        except Exception:
            log.exception("Agent run %s failed", run.id)
            run.status = RunStatus.failed
            run.error = "The agent failed unexpectedly. The error was logged."
            run.answer = "Something went wrong while answering. Please try again."
            run.answer_source = "template"
        else:
            run.status = _status(final)
            run.answer, run.answer_source = final.get("answer"), final.get("answer_source")
            run.error = final.get("blocked") if run.status == RunStatus.failed else None

    run.intent = {**(final.get("plan") or {}), "plan_source": final.get("plan_source")}
    run.steps = final.get("steps", [])
    run.result = {"data": final.get("result"), "tool_calls": final.get("tool_calls", []),
                  "concepts": final.get("concepts", [])}
    run.sources = _sources(final.get("tool_calls", []))
    run.warnings = list(dict.fromkeys(final.get("warnings", []) + final.get("failures", [])))
    run.finished_at = utcnow()
    run.duration_ms = int((time.perf_counter() - started) * 1000)
    if conversation is not None:
        conversation.updated_at = utcnow()
    record_event(db, org_id=user.org_id, actor_user_id=user.id, actor_label=user.email, action="agent.run",
                 target_type="workflow" if workflow else "conversation",
                 target_id=str(workflow.id if workflow else conversation.id) if (workflow or conversation) else None,
                 status="success" if run.status in (RunStatus.succeeded, RunStatus.partial) else "failure",
                 run_id=str(run.id), duration_ms=run.duration_ms,
                 details={"trigger": trigger, "question": question[:300], "intent": run.intent.get("intent"),
                          "run_status": run.status.value,
                          "tools": [c["tool"] for c in run.result["tool_calls"]],
                          "sources": sorted({s["connector_name"] for s in run.sources if s.get("connector_name")}),
                          "llm": f"{run.llm_provider}/{run.llm_model}", "error": run.error},
                 commit=False)
    db.commit()
    return run
