"""MCP layer: the controlled interface between the AI agent and enterprise data.

- context.py    who is calling (organization, user, role, agent run)
- retrieval.py  read one ontology concept live from its approved sources
- tools.py      the three read-only lookup tools and their typed inputs
- gateway.py    tool registry, validation, permissions, limits and recording
- server.py     the MCP server (in-process for the agent, Streamable HTTP at /mcp)
"""
