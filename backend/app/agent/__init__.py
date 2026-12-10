"""The Nexora AI agent: a LangGraph flow that answers business questions through MCP tools.

- plan.py      the structured plan the agent works from, and the rule-based parser
- llm.py       configurable LLM providers (xAI Grok, deterministic mock)
- analysis.py  deterministic correlation and calculations (the model never does arithmetic)
- grounding.py checks that a written answer only uses retrieved facts
- graph.py     the LangGraph orchestration
- runner.py    runs the graph for a user and records the run
"""
