"""Configurable LLM providers.

The model is used for two narrow jobs, both with structured JSON output:
1. turn the question into an AgentPlan;
2. write a short answer from facts the backend already computed.
It never sees connector credentials, never queries data, and never computes
totals. "mock" is deterministic and needs no API key; "xai" calls Grok through
xAI's OpenAI-compatible Chat Completions API.
"""
from __future__ import annotations

import json
import logging
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.agent.plan import AgentPlan, rule_based_plan
from app.core.config import Settings, get_settings

log = logging.getLogger("nexora.llm")


class LLMError(Exception):
    """Safe to show: never contains the API key or the raw provider response."""


class WrittenAnswer(BaseModel):
    answer: str = Field(max_length=2000, description="The answer in plain sentences, using only the given facts.")


PLAN_SYSTEM = """You turn business questions into a JSON plan for Nexora, an enterprise data assistant.
Supported analyses:
- customer_screen: find customers whose total purchases pass a threshold and/or who have unpaid invoices.
- customer_overview: one customer's details, orders and invoices (by customer ID such as C-1001, or by name).
- unsupported: anything else (general knowledge, writing, other data, or changing data).
Business vocabulary (concept: aliases): {vocabulary}
Rules: copy amounts exactly as numbers (100,000 -> 100000; 1.5 lakh -> 150000). "more than" is gt, "at least" is gte.
Use currency PKR when the question says Rs., rupees or PKR. Never invent customer IDs. Reply with JSON only."""

ANSWER_SYSTEM = """You write the final answer for Nexora, an enterprise data assistant.
Use ONLY the facts in the JSON you are given. Do not add customers, amounts, counts, IDs or statuses that are not
in the facts, and do not do new arithmetic: every number you write must appear in the facts.
Write 2 to 5 short sentences for a business manager. Mention data-quality warnings if there are any.
Amounts are already formatted in the facts; reuse those strings. Reply with JSON: {"answer": "..."}."""


class LLMProvider(Protocol):
    name: str
    model: str

    def plan(self, question: str, vocabulary: dict[str, list[str]]) -> AgentPlan: ...

    def write_answer(self, question: str, facts: dict) -> str | None: ...


class MockProvider:
    """Deterministic: the rule-based parser plans, and the backend's template writes the answer."""

    name = "mock"

    def __init__(self, settings: Settings):
        self.model = "rule-based"

    def plan(self, question: str, vocabulary: dict[str, list[str]]) -> AgentPlan:
        return rule_based_plan(question, vocabulary)

    def write_answer(self, question: str, facts: dict) -> str | None:
        return None  # use the deterministic template


class XaiProvider:
    """xAI Grok via the OpenAI-compatible /chat/completions endpoint with JSON-schema output."""

    name = "xai"

    def __init__(self, settings: Settings):
        if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value().strip():
            raise LLMError("LLM_PROVIDER is xai but LLM_API_KEY is not set.")
        self.model = settings.llm_model
        self._key = settings.llm_api_key.get_secret_value().strip()
        self._url = settings.llm_base_url.rstrip("/") + "/chat/completions"
        self._temperature = settings.llm_temperature
        self._max_tokens = settings.llm_max_tokens
        self._timeout = settings.llm_timeout_seconds

    def _complete(self, system: str, user: str, schema_name: str, schema: dict) -> dict:
        body = {
            "model": self.model,
            "temperature": self._temperature,
            "max_tokens": self._max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": schema_name, "schema": schema, "strict": False}},
        }
        try:
            resp = httpx.post(self._url, json=body, timeout=self._timeout,
                              headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
        except httpx.TimeoutException:
            raise LLMError("The language model did not respond in time.") from None
        except httpx.HTTPError:
            raise LLMError("The language model could not be reached.") from None
        if resp.status_code in (401, 403):
            raise LLMError("The language model rejected the API key.")
        if resp.status_code == 429:
            raise LLMError("The language model is rate limiting requests. Try again shortly.")
        if resp.status_code >= 400:
            raise LLMError(f"The language model returned an error (HTTP {resp.status_code}).")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
            return json.loads(content)
        except (KeyError, IndexError, TypeError, ValueError):
            raise LLMError("The language model returned output that is not valid JSON.") from None

    def plan(self, question: str, vocabulary: dict[str, list[str]]) -> AgentPlan:
        vocab = "; ".join(f"{k}: {', '.join(v) or '-'}" for k, v in vocabulary.items())
        data = self._complete(PLAN_SYSTEM.format(vocabulary=vocab), question, "agent_plan",
                              AgentPlan.model_json_schema())
        try:
            return AgentPlan.model_validate(data)
        except ValidationError:
            raise LLMError("The language model returned a plan that does not match the schema.") from None

    def write_answer(self, question: str, facts: dict) -> str | None:
        data = self._complete(ANSWER_SYSTEM, json.dumps({"question": question, "facts": facts}, default=str),
                              "written_answer", WrittenAnswer.model_json_schema())
        try:
            return WrittenAnswer.model_validate(data).answer.strip()
        except ValidationError:
            raise LLMError("The language model returned an answer that does not match the schema.") from None


PROVIDERS = {"mock": MockProvider, "xai": XaiProvider}


def get_provider(settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    cls = PROVIDERS.get(settings.llm_provider.strip().lower())
    if cls is None:
        raise LLMError(f"Unknown LLM_PROVIDER '{settings.llm_provider}'. Use mock or xai.")
    return cls(settings)


def describe(settings: Settings | None = None) -> dict:
    """Public, secret-free description of the LLM configuration."""
    s = settings or get_settings()
    provider = s.llm_provider.strip().lower()
    return {
        "provider": provider,
        "model": "rule-based" if provider == "mock" else s.llm_model,
        "base_url": None if provider == "mock" else s.llm_base_url,
        "temperature": s.llm_temperature,
        "max_tokens": s.llm_max_tokens,
        "api_key_configured": bool(s.llm_api_key and s.llm_api_key.get_secret_value().strip()),
        "ready": provider == "mock" or bool(s.llm_api_key and s.llm_api_key.get_secret_value().strip()),
    }
