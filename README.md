# Nexora: Enterprise AI Context & Integration Layer

Nexora connects business systems, maps their data to a shared business ontology, and lets an AI agent answer questions through governed, read-only tools, with sources for every answer.

**Current release: v1.0 MVP.** v1.0 makes Nexora ready for a first client deployment:

- Sessions that can be signed out, with rotating refresh tokens and sign-in lockout.
- One permission matrix enforced on every endpoint.
- Tool governance per role.
- Allowed hosts and required TLS for client connections, plus encryption-key rotation.
- An audit log screen with filters, CSV export and agent-run inspection.
- Tenant isolation tests.
- A hardened production Docker Compose with automatic HTTPS. See [docs/deployment.md](docs/deployment.md).

Nexora connects to a PostgreSQL database, a MongoDB store and a REST API, validates their records, maps them to a shared ontology (Customer, Order, Invoice) after administrator approval, and answers business questions through an AI agent. The agent is a LangGraph flow that reads data only through three read-only MCP tools, does every calculation in backend code, and shows the source records behind each number. See [Roadmap](#roadmap).

![AI Agent](docs/screenshots/05-agent.png)

## Quick start (Docker)

You need Docker with Compose v2.

```bash
cp .env.example .env
# Edit .env and replace every CHANGE_ME value
docker compose up --build
```

| Service | URL |
| --- | --- |
| Web app | http://localhost:8080 |
| API | http://localhost:8000/api/v1 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Demo customer database (PostgreSQL) | localhost:5433 |
| Demo order store (MongoDB) | localhost:27017 |
| Demo invoice API (REST) | http://localhost:8081 |

When the backend starts, it runs database migrations. If `SEED_ON_START=true`, it also seeds development data. Sign in with the `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` or `SEED_MANAGER_EMAIL` / `SEED_MANAGER_PASSWORD` values from your `.env`.

> **Development data.** The seed script creates a demo organization ("Nexora Demo Organization"), an administrator, a manager, the three connectors and the MVP ontology. With `SEED_DEMO_CONNECTORS=true` it pre-fills the connectors with the demo sources' settings from `.env`, but leaves them **untested**: nothing is marked connected until a real test passes. It refuses to run when `APP_ENV=production`.
>
> This compose file is for local development. For a client deployment, use `docker-compose.prod.yml` and follow [docs/deployment.md](docs/deployment.md).
>
> The three demo sources in `demo-sources/` are separate systems with their own data and different field names (`client_id`, `client_ref`, `accountHolderId`...). Nexora connects to them with read-only accounts. A few records are deliberately invalid so validation has something to catch.

### Demo walkthrough (about 2 minutes)

1. Sign in as the administrator and open **Integrations**. For each connector: **Test connection**, **Discover schema**, **Sync records**.
2. Open **Ontology Studio → Mappings**. Review the suggested field mappings (each states why it was suggested), then approve, edit or reject them. "Approve high-confidence" approves the 90%+ suggestions in one go.
3. Open **Data Sources** to see each dataset's schema, the invalid records with their errors, and the original record next to its normalized form.
4. Open **Ontology Studio → Graph** to edit concepts, aliases, properties and relationships. The **Dashboard** shows the whole pipeline with live counts.
5. Open **AI Agent** and ask *"Show me customers who have purchased more than Rs. 100,000 and have unpaid invoices."* With the demo data the answer is C-1004, C-1001, C-1010 and C-1007, and C-1002 and C-1005 are flagged for review because one of their records failed validation. Select a customer to see the orders and invoices behind the numbers, and open **Tools, sources and steps** to see each MCP tool call. Follow up with *"Show the orders and invoices for C-1004"*.
6. Open **Workflows** to run the same analysis as a saved workflow, change the threshold, and see the run history. Managers can run it; only administrators can change its saved default.

## Local development (without Docker for the app)

```bash
# Database only
docker compose up -d platform-db

# Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export $(grep -v '^#' ../.env | xargs)      # or set DATABASE_URL etc. yourself
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload --port 8000

# Frontend (new terminal)
cd frontend
npm install
npm run dev          # http://localhost:5173, proxies /api to :8000
```

To regenerate the frontend's typed API client after you change backend schemas, run `npm run gen:api` while the backend is running.

## Tests

```bash
cd backend
python -m pytest                                   # SQLite, fast
TEST_DATABASE_URL=postgresql+psycopg://u:p@localhost:5432/nexora_test python -m pytest   # against Postgres
```

Tests drop and recreate every table, so never point `TEST_DATABASE_URL` at a database you care about.

Integration tests run against the real demo sources: the three connectors, plus the business question answered end to end by the agent. Start the sources with `docker compose up -d customers-db orders-db invoice-api`, then:

```bash
RUN_INTEGRATION=1 CUSTOMERS_DB_HOST=localhost CUSTOMERS_DB_PORT=5433 ORDERS_MONGO_HOST=localhost \
  INVOICE_API_BASE_URL=http://localhost:8081 \
  CUSTOMERS_DB_PASSWORD=... ORDERS_MONGO_PASSWORD=... INVOICE_API_KEY=... python -m pytest
```

Frontend checks: `npm run typecheck`, `npm run lint`, `npm run build`.

## Architecture

```
frontend/   React + TypeScript + Vite + Tailwind CSS + shadcn/ui + React Router + TanStack Query
backend/    FastAPI + SQLAlchemy 2 + Alembic + Pydantic
  app/core/       config (env-based, production checks), security (bcrypt, JWT), permissions (the role matrix), logging with secret redaction, errors, auth dependencies
  app/db/         engine/session, models (every org-owned table has organization_id)
  app/integrations/  read-only connector adapters: postgres, mongodb, rest_api (test, discover, fetch), plus the outbound policy (allowed hosts, TLS)
  app/modules/    auth (sessions), organizations, connectors, schema_registry, ontology, semantic (mappings + normalization), agent, workflows, governance, dashboard, audit, health
  app/mcp/        MCP server (official mcp SDK), gateway (validation, permissions, limits, recording) and the three lookup tools
  app/agent/      LangGraph flow, LLM providers (xAI Grok, mock), deterministic analysis and the grounding check
  alembic/        migrations
  scripts/        seed.py (development seed), bootstrap.py (first production admin), users.py (add, disable, reset), rotate_secrets.py
deploy/         Caddyfile and .env.production.example for docker-compose.prod.yml
  tests/          pytest API tests
demo-sources/   demo customer database, order store and invoice API (local development data only)
docker-compose.yml  platform-db (Postgres 16), backend, frontend (nginx serving the build and proxying /api), plus the three demo sources
docs/screenshots/   screenshots of every page
docs/reports/       completion report for each release
```

Design rules in place from v0.1:

- The frontend only calls the backend API. It never connects to a database.
- Every query on organization-owned data is scoped by the `organization_id` from the signed token, never from request input.
- Connector settings returned by the API are allow-listed, so secrets are never sent to the browser.
- Logs pass through a redaction filter that masks passwords, tokens, API keys and connection-string credentials.
- Audit events are append-only. The API has no update or delete routes for them.

How the v0.2 data layer works:

- **Connectors are read-only.** PostgreSQL sessions run with `default_transaction_read_only` and a statement timeout; MongoDB only runs `find()` with a limit; the REST connector only sends `GET`, only to paths on the configured host, never follows redirects, and times out. No connector accepts a query from outside: callers can only name a discovered dataset.
- **Secrets** (database passwords, API keys, tokens) are encrypted at rest with a key derived from `CONNECTOR_SECRET_KEY`. The API never returns them, only which ones are set.
- **Schema registry.** Discovery turns each table, collection or endpoint into a versioned JSON Schema. A new version is created only when the fields change, or when an administrator edits the rules (types and required flags), which re-validates the stored records.
- **Validation.** Every synced record is checked against its schema. Missing required fields and wrong types are recorded per record. The original payload is always kept unchanged.
- **Mappings.** A rule-based matcher (no LLM) suggests which concept a dataset represents and which property each field maps to, using concept names, aliases and a synonym table, and states why. Suggestions do nothing until an administrator approves them. A dataset maps to one concept.
- **Normalization.** Only approved mappings are used. Values are converted strictly to the property type (identifiers are trimmed and upper-cased, numbers must look like numbers, dates must be ISO dates). Anything that does not convert is reported, not guessed. Each canonical record keeps its source connector, dataset, source key and the source field behind every value.

How the v0.3 agent works:

```
question ─▶ understand ─▶ resolve concepts ─▶ check permissions ─▶ call MCP tools ─▶ correlate + calculate ─▶ write + verify ─▶ answer
            (LLM: plan)   (approved mappings)  (gateway roles)     (read-only)        (backend code)          (LLM, then checked)
```

- **MCP server and gateway.** `app/mcp/server.py` is a real MCP server built with the official `mcp` SDK. It exposes exactly three tools: `lookup_customers` (customer database), `lookup_orders` (order store) and `lookup_invoices` (invoice service). They have typed inputs, are annotated read-only, and none accepts a query, table name or URL. Every call goes through `app/mcp/gateway.py`, which validates the arguments, checks the caller's role, applies per-run and per-call limits, runs the tool in the caller's organization, and records a `ToolInvocation` row and an audit event, including denied and failed calls.
- **What a tool reads.** A tool reads its concept live from the datasets an administrator mapped to it (approved mappings only), through the read-only connectors. Each record is validated against the registered schema and normalized with the approved mappings. Records that fail are left out and reported by ID with the reason; they are never guessed. Every record returned carries its connector, dataset and source key.
- **LangGraph agent.** `app/agent/graph.py` runs the flow above. The agent calls the tools through an MCP client session (in-process), so it uses exactly the interface an external client would.
- **The model never does the math.** The LLM only turns the question into a structured plan (JSON schema) and phrases the final answer. Joins happen only on the canonical `customer_id`; totals, unpaid statuses and thresholds are computed in `app/agent/analysis.py`. Before a model-written answer is shown, `app/agent/grounding.py` checks that every number and ID in it appears in the computed results; if not, the computed answer is shown instead and the run says why.
- **LLM providers.** `LLM_PROVIDER=mock` (default) is deterministic and needs no key: a rule-based parser plans and a template writes the answer. `LLM_PROVIDER=xai` calls Grok through xAI's OpenAI-compatible API with `LLM_MODEL`, `LLM_API_KEY`, `LLM_TEMPERATURE` and `LLM_MAX_TOKENS`. The key is never returned by the API or logged. If the model is unreachable or returns invalid output, the run falls back to the rule-based plan or the computed answer.
- **Honest results.** A customer whose result could change because of a left-out record (for example an unpaid invoice with no amount) is listed under "Needs review" instead of being silently included or dropped. A source that cannot be read stops the run with a clear message rather than returning a partial answer that looks complete.
- **Runs are recorded.** Each question is an `AgentRun` with the user, organization, question, plan, steps, tools called, sources, warnings, status, timing and result. Each tool call is a `ToolInvocation`. The audit log gets an `agent.run` event and one `mcp.tool_call` event per call, linked by run ID. No secrets or full source payloads are written to the audit log.
- **Workflow.** "High-value customers with unpaid invoices" is a saved workflow (`purchase_threshold`, `require_unpaid`, `comparison`). Running it skips the model and uses the saved or one-off parameters, then goes through the same tools, analysis and recording.

**Using the MCP server from an external client.** The same server is served over Streamable HTTP at `http://localhost:8000/mcp`. Send a Nexora access token from `/api/v1/auth/login`. It lasts 15 minutes. Behind the production proxy, the endpoint is `https://<domain>/mcp`. Send it as `Authorization: Bearer <token>`. Tool calls run as that user, in that user's organization, and are recorded with channel `mcp_http`. Set `MCP_HTTP_ENABLED=false` to turn it off.

## API

All routes are under `/api/v1`. Every route except health, login and refresh needs `Authorization: Bearer <token>`. The Who column names the role that has the permission (see `app/core/permissions.py`).

| Method | Path | Who | Purpose |
| --- | --- | --- | --- |
| GET | /health | public | Liveness |
| GET | /health/ready | public | Readiness (database check), 503 when degraded |
| POST | /auth/login | public | Email and password login. Returns a 15-minute access token and sets the refresh cookie. |
| POST | /auth/refresh | refresh cookie | New access token; the refresh token rotates |
| POST | /auth/logout | signed in | Revokes this session and clears the cookie |
| GET | /auth/me | signed in | Current user and their permissions |
| GET | /auth/sessions | signed in | Your active sessions |
| POST | /auth/sessions/{id}/revoke, /auth/sessions/revoke-others | signed in | Sign out one session or all others |
| GET | /org | signed in | Organization workspace |
| PATCH | /org | admin | Update organization name and workspace settings |
| GET | /dashboard/summary | signed in | Metrics (each tagged `live`, `demo_seed` or `not_available`), connector health, recent activity |
| GET | /connectors | signed in | Connector catalog with the actions available to the caller |
| GET | /connectors/{id} | signed in | One connector |
| GET | /connectors/{id}/status | signed in | Connector status |
| GET | /audit | admin | Audit log, filterable by action (or `prefix.`), status, actor, run ID, tool and date range |
| GET | /audit/facets | admin | Actions and people that appear in the log |
| GET | /audit/export.csv | admin | Filtered log as CSV (up to 10,000 rows; the export is audited) |
| GET | /governance/tools | admin | MCP tools with per-role permission and 7-day usage |
| PUT | /governance/tools/{tool}/roles/{role} | admin | Turn a tool on or off for a role |
| GET | /governance/permissions | admin | The role permission matrix |
| PUT | /connectors/{id}/config | admin | Save connection settings; secrets are write-only |
| POST | /connectors/{id}/test | admin | Test the connection (marks connected or failed) |
| POST | /connectors/{id}/discover | admin | Discover datasets, register schemas, suggest mappings |
| POST | /connectors/{id}/sync | admin | Fetch, validate, store and normalize records |
| GET | /connectors/{id}/datasets/{dataset}/preview | admin | Read a few records live from the source |
| GET | /schemas, /schemas/{id} | signed in | Registered schemas with versions, fields, mappings and record counts |
| PATCH | /schemas/{id} | admin | Edit field types and required flags (new version, re-validates) |
| POST | /schemas/{id}/validate | signed in | Validate a sample record without storing it |
| GET | /records | admin | Stored records with original payload, validation errors and normalized form |
| GET | /ontology | signed in | Concepts (with mapped fields) and relationships |
| POST, PATCH, DELETE | /ontology/concepts[/{id}] | admin | Manage concepts, aliases and properties (deletes are refused while in use) |
| POST, PATCH, DELETE | /ontology/relationships[/{id}] | admin | Manage relationships and their join properties |
| PUT | /ontology/layout | admin | Save concept positions on the canvas |
| GET, POST | /mappings | signed in / admin | List mappings; add a mapping for an unmapped field |
| POST | /mappings/suggest | admin | Re-run suggestions (never touches reviewed mappings) |
| PATCH | /mappings/{id} | admin | Change the target (goes back to awaiting review) |
| POST | /mappings/{id}/approve, /reject | admin | Approve, reject, or revoke an approved mapping |
| GET | /entities?concept=Customer | signed in | Canonical records of a concept, built only from approved mappings |
| POST | /agent/chat | signed in | Ask the agent a question (starts or continues a conversation); returns the full run |
| GET | /agent/conversations, /agent/conversations/{id} | signed in | Your conversations and their runs |
| GET | /agent/runs, /agent/runs/{id} | signed in | Agent runs with steps, tool calls, sources and result (admins see all, others their own) |
| GET | /agent/settings | signed in | LLM provider, model, limits and graph (never the key) |
| GET | /mcp/tools | signed in | Tools registered with the MCP gateway and whether you may use each |
| GET | /workflows, /workflows/{key} | signed in | Saved workflows with run counts |
| PATCH | /workflows/{key} | admin | Change saved parameters (threshold) or turn the workflow on or off |
| POST | /workflows/{key}/run | signed in | Run the workflow, optionally with a one-off threshold |
| GET | /workflows/{key}/runs | signed in | Run history |
| POST | /mcp (not under /api/v1) | bearer token | MCP Streamable HTTP endpoint for external MCP clients |

## Environment variables

See [.env.example](.env.example). Each variable is documented there. Secrets are only ever read from the environment.

**Corporate proxy CA (optional).** If image builds must trust a proxy CA, pass it as the BuildKit secret `ca_bundle`, for example in a local `docker-compose.override.yml`:

```yaml
services:
  backend:  { build: { secrets: [ca_bundle] } }
  frontend: { build: { secrets: [ca_bundle] } }
secrets:
  ca_bundle: { file: /path/to/ca-bundle.crt }
```

## Roadmap

| Release | Scope |
| --- | --- |
| v0.1 Foundation (done) | App shell, 8 pages, auth foundation, org workspace, connector catalog, dashboard, audit log |
| v0.2 Integration & Semantic Layer (done) | PostgreSQL, MongoDB and REST connectors, schema registry and validation, normalization, Ontology Studio, mapping approval |
| v0.3 AI Agent (done) | MCP server and gateway with 3 read-only tools, LangGraph agent, xAI Grok LLM provider with a mock mode, chat, the high-value unpaid-invoice workflow |
| v1.0 MVP (done) | Sessions with refresh and revocation, lockout, permission matrix on every route, tool governance, outbound host allowlist and TLS, key rotation, audit UI with export and run inspection, tenant isolation tests, production Compose with HTTPS, deployment guide |

## Security model

The [project guide](https://claude.ai/artifact/CMuM2hSNx1bsUia1KBfmSP) explains the security model in plain words. In short:

- **Read-only, three times over.** The client creates a read-only login. Nexora opens every session read-only, with a timeout. No query text, table names or URLs are ever accepted from users or the AI.
- **Credentials.** Connector secrets are encrypted at rest with Fernet and are never returned or logged. `CONNECTOR_SECRET_KEY_PREVIOUS` plus `python -m scripts.rotate_secrets` rotates the key.
- **Outbound policy.** `CONNECTOR_ALLOWED_HOSTS` lists the hosts connectors may reach. Cloud metadata addresses are always blocked. TLS to client systems is required outside development. The policy is checked when a connector is saved and again before every connection.
- **Sign-in.** Access tokens last 15 minutes and are kept in memory, never in localStorage. They are renewed with a rotating refresh token in an HttpOnly, SameSite=Strict cookie. Reuse of an old refresh token ends the session. Sign-out revokes the session on the server, and five wrong passwords lock the account for 15 minutes.
- **Permissions.** `app/core/permissions.py` is the single permission matrix. Every route depends on `require_permission(...)`, and a test walks all routes to prove it. Admins can turn each MCP tool on or off per role on **Tool governance**.
- **Tenant isolation.** Every query is scoped to the caller's organization. `tests/test_tenant_isolation.py` checks lists, direct IDs, tools, audit and exports against a second organization.
- **Audit.** Every sign-in, configuration change, mapping review, agent run, tool call, policy change and export is recorded. Secrets are scrubbed.
- **Production.** The app refuses to start with weak secrets or an empty host list. API docs are hidden. Cookies are Secure. Caddy adds HTTPS and HSTS, nginx sends a strict CSP, the database sits on an internal network, and the backend runs read-only as a non-root user with no Linux capabilities.

## Known limitations (v1.0)

- The agent understands a fixed set of analyses: screening customers by purchase total and/or unpaid invoices, and one customer's orders and invoices. Other questions get an explanation of what it can answer. With `LLM_PROVIDER=mock`, questions are read by a rule-based parser, so unusual phrasing may not be understood; `xai` handles phrasing better but still maps onto the same analyses.
- Tools read their source live on every call, up to `SYNC_MAX_RECORDS_PER_DATASET` records per dataset, and filter in the backend. That is fine for the demo volumes but not for large tables; pushing filters down to the sources is planned.
- Amounts are compared in one currency (the question's, or the organization's default, PKR). Orders in another currency are left out of totals and reported; there is no currency conversion.
- Each question is answered on its own. Follow-ups such as "what about the second one?" are not resolved from earlier turns.
- A chat request waits for the whole run (usually under a second on the demo data). There is no streaming of steps yet; the page shows a progress indicator.
- Arguments that break an MCP tool's own input schema over HTTP are rejected by the MCP SDK before they reach the gateway, so they are not recorded as tool invocations. Calls from the agent are always recorded.
- There are two fixed roles, admin and manager. Admins can change tool permissions per role, but the rest of the permission matrix is fixed in code. People are added and disabled with `python -m scripts.users`; there is no user-management screen yet.
- External MCP clients authenticate with a normal 15-minute access token. Long-lived personal API tokens are not available yet.
- There is no single sign-on (SAML or OIDC) and no multi-factor authentication yet.
- From v0.2: sync is on demand, mapping suggestions are rule-based and English-only, each dataset maps to one concept, and the REST connector supports API key and bearer authentication (not OAuth).
- The frontend bundle is about 980 kB (310 kB gzipped), mostly React Flow. Route-level code splitting is planned.
