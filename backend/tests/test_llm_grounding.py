"""LLM providers, the plan parser and the grounding check."""
import json

import httpx
import pytest

from app.agent import grounding, llm
from app.agent.plan import AgentPlan, rule_based_plan
from app.core.config import Settings
from tests.agent_fixtures import QUESTION
from tests.test_agent import agent_sources, ask, ready  # noqa: F401  (fixtures)

VOCAB = {"Customer": ["Client", "Account Holder"], "Order": ["Purchase"], "Invoice": ["Bill"]}


@pytest.mark.parametrize("question,expected", [
    (QUESTION, {"intent": "customer_screen", "purchase_threshold": 100000, "require_unpaid": True, "currency": "PKR"}),
    ("Which clients bought over 1.5 lakh?", {"intent": "customer_screen", "purchase_threshold": 150000,
                                             "require_unpaid": False}),
    ("Customers with at least 50k purchases and outstanding bills",
     {"intent": "customer_screen", "purchase_threshold": 50000, "comparison": "gte", "require_unpaid": True}),
    ("Which account holders have unpaid bills?", {"intent": "customer_screen", "purchase_threshold": None,
                                                  "require_unpaid": True}),
    ("Show orders for c1004", {"intent": "customer_overview", "customer_id": "C-1004"}),
    ("What is the capital of France?", {"intent": "unsupported"}),
])
def test_rule_based_plan(question, expected):
    plan = rule_based_plan(question, VOCAB).model_dump()
    assert {k: plan[k] for k in expected} == expected


def test_verify_accepts_grounded_and_rejects_invented_values():
    facts = {"matches": [{"customer_id": "C-1004", "total_purchases": "Rs. 210,000", "unpaid_invoices": 2}],
             "summary": {"customers_evaluated": 7, "matched": 1}}
    assert grounding.verify("1 of 7 customers matched: C-1004 bought Rs. 210,000 and has 2 unpaid invoices.", facts) == []
    problems = grounding.verify("C-1005 bought Rs. 999,000.", facts)
    assert any("C-1005" in p for p in problems) and any("999,000" in p for p in problems)


def test_unknown_provider_and_missing_key():
    with pytest.raises(llm.LLMError):
        llm.get_provider(Settings(llm_provider="openai-ish"))
    with pytest.raises(llm.LLMError, match="LLM_API_KEY"):
        llm.get_provider(Settings(llm_provider="xai", llm_api_key=None))


def _fake_xai(monkeypatch, plan: dict | str, answer: str | Exception):
    calls = []

    def post(url, json=None, headers=None, timeout=None):
        calls.append({"url": url, "body": json, "headers": headers})
        schema = json["response_format"]["json_schema"]["name"]
        if schema == "agent_plan":
            content = plan if isinstance(plan, str) else __import__("json").dumps(plan)
        else:
            if isinstance(answer, Exception):
                raise answer
            content = __import__("json").dumps({"answer": answer})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", post)
    monkeypatch.setenv("LLM_PROVIDER", "xai")
    monkeypatch.setenv("LLM_API_KEY", "xai-test-key")
    monkeypatch.setenv("LLM_MODEL", "grok-test")
    from app.core.config import get_settings
    get_settings.cache_clear()
    return calls


@pytest.fixture
def clear_settings():
    from app.core.config import get_settings
    yield
    get_settings.cache_clear()


GOOD_PLAN = {"intent": "customer_screen", "concepts": ["Customer", "Order", "Invoice"], "purchase_threshold": 100000,
             "comparison": "gt", "currency": "PKR", "require_unpaid": True, "reasoning": "High value with unpaid."}


def test_xai_plans_and_writes_a_grounded_answer(client, admin_headers, ready, monkeypatch, clear_settings):
    calls = _fake_xai(monkeypatch, GOOD_PLAN,
                      "3 customers match: C-1004 (Rs. 210,000), C-1001 (Rs. 115,000) and C-1007 (Rs. 101,000).")
    run = ask(client, admin_headers)["run"]
    assert run["llm_provider"] == "xai" and run["llm_model"] == "grok-test"
    assert run["intent"]["plan_source"] == "llm"
    assert run["answer_source"] == "llm" and run["answer"].startswith("3 customers match")
    assert calls[0]["url"].endswith("/chat/completions")
    assert calls[0]["headers"]["Authorization"] == "Bearer xai-test-key"
    # The model saw computed facts, never connector settings or secrets.
    facts = json.dumps(calls[1]["body"])
    assert "pg-secret-value" not in facts and "Rs. 210,000" in facts
    assert "xai-test-key" not in json.dumps(run)


def test_xai_invented_numbers_fall_back_to_the_template(client, admin_headers, ready, monkeypatch, clear_settings):
    _fake_xai(monkeypatch, GOOD_PLAN, "C-1004 owes Rs. 5,000,000 and C-1099 is also overdue.")
    run = ask(client, admin_headers)["run"]
    assert run["answer_source"] == "template"
    assert "5,000,000" not in run["answer"] and "C-1099" not in run["answer"]
    assert any("not in the data" in w for w in run["warnings"])
    assert [r["customer_id"] for r in run["result"]["data"]["rows"]] == ["C-1004", "C-1001", "C-1007"]


def test_xai_invalid_plan_falls_back_to_rules(client, admin_headers, ready, monkeypatch, clear_settings):
    _fake_xai(monkeypatch, "this is not json", "irrelevant")
    run = ask(client, admin_headers)["run"]
    assert run["intent"]["plan_source"] == "rules"
    assert any("not valid JSON" in w for w in run["warnings"])
    assert run["result"]["data"]["summary"]["matched"] == 3


def test_xai_outage_still_answers_from_data(client, admin_headers, ready, monkeypatch, clear_settings):
    _fake_xai(monkeypatch, GOOD_PLAN, httpx.ConnectError("down"))
    run = ask(client, admin_headers)["run"]
    assert run["answer_source"] == "template" and run["result"]["data"]["summary"]["matched"] == 3
    assert any("could not be reached" in w for w in run["warnings"])


def test_plan_schema_is_strict_about_intents():
    with pytest.raises(Exception):
        AgentPlan.model_validate({"intent": "delete_everything"})
