# Nexora: Enterprise AI Context & Integration Layer

Nexora connects business systems, maps their data to a shared business ontology, and lets an AI agent answer questions through governed, read-only tools, with sources for every answer.

**Current release: v0.1 Foundation.** It includes the application shell, authentication foundation, organization workspace, connector catalog, dashboard and audit log. Data connectors and the ontology arrive in v0.2, and the AI agent in v0.3. See [Roadmap](#roadmap).

![Dashboard](docs/screenshots/01-dashboard.png)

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

When the backend starts, it runs database migrations. If `SEED_ON_START=true`, it also seeds development data. Sign in with the `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD` or `SEED_MANAGER_EMAIL` / `SEED_MANAGER_PASSWORD` values from your `.env`.

> **Development data.** The seed script creates a demo organization ("Nexora Demo Organization"), an administrator, a manager and three unconfigured connectors. It creates no fake connection statuses or metrics. It refuses to run when `APP_ENV=production`.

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

Frontend checks: `npm run typecheck`, `npm run lint`, `npm run build`.

## Architecture

```
frontend/   React + TypeScript + Vite + Tailwind CSS + shadcn/ui + React Router + TanStack Query
backend/    FastAPI + SQLAlchemy 2 + Alembic + Pydantic
  app/core/       config (env-based), security (bcrypt, JWT), logging with secret redaction, error handling, auth dependencies
  app/db/         engine/session, models (every org-owned table has organization_id)
  app/modules/    auth, organizations, connectors, dashboard, audit, health
  alembic/        migrations
  scripts/seed.py reproducible development seed
  tests/          pytest API tests
docker-compose.yml  platform-db (Postgres 16), backend, frontend (nginx serving the build and proxying /api)
docs/screenshots/   v0.1 screenshots
```

Design rules in place from v0.1:

- The frontend only calls the backend API. It never connects to a database.
- Every query on organization-owned data is scoped by the `organization_id` from the signed token, never from request input.
- Connector settings returned by the API are allow-listed, so secrets are never sent to the browser.
- Logs pass through a redaction filter that masks passwords, tokens, API keys and connection-string credentials.
- Audit events are append-only. The API has no update or delete routes for them.

The full plan, covering the MCP gateway, LangGraph agent and the four-day roadmap, is in the project's architecture doc.

## API (v0.1)

All routes are under `/api/v1`. Every route except health and login needs `Authorization: Bearer <token>`.

| Method | Path | Who | Purpose |
| --- | --- | --- | --- |
| GET | /health | public | Liveness |
| GET | /health/ready | public | Readiness (database check), 503 when degraded |
| POST | /auth/login | public | Email and password login, returns a JWT |
| POST | /auth/logout | signed in | Records logout (the client discards its token) |
| GET | /auth/me | signed in | Current user |
| GET | /org | signed in | Organization workspace |
| PATCH | /org | admin | Update organization name and workspace settings |
| GET | /dashboard/summary | signed in | Metrics (each tagged `live`, `demo_seed` or `not_available`), connector health, recent activity |
| GET | /connectors | signed in | Connector catalog with the actions available to the caller |
| GET | /connectors/{id} | signed in | One connector |
| GET | /connectors/{id}/status | signed in | Connector status |
| GET | /audit | admin | Paginated audit log |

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
| v0.1 Foundation | App shell, 8 pages, auth foundation, org workspace, connector catalog, dashboard, audit log |
| v0.2 Integration & Semantic Layer | PostgreSQL, MongoDB and REST connectors, schema registry and validation, normalization, Ontology Studio, mapping approval |
| v0.3 AI Agent | MCP server and gateway with 3 read-only tools, LangGraph agent, xAI Grok LLM provider with a mock mode, chat, the high-value unpaid-invoice workflow |
| v1.0 MVP | Complete auth and RBAC, tenant isolation tests, tool governance, audit UI, hardening, production Compose, full documentation |

## Known limitations (v0.1)

- Connectors cannot be configured or tested yet. Their buttons are disabled and explain why (v0.2).
- Validated records, ontology concepts and active workflows show "Available in v0.x" instead of a number.
- Data Sources, Ontology Studio, AI Agent and Workflows are placeholder pages that describe what arrives next.
- Tokens are stateless JWTs stored in the browser. Logout does not revoke a token on the server, and there is no refresh token yet (v1.0).
- Role checks exist on the backend for admin-only routes (`PATCH /org`, `/audit`). The full permission matrix lands in v1.0.
- The shadcn/ui components live in `frontend/src/components/ui`. The build environment could not reach the shadcn registry, so they were written by hand in the same style. `components.json` is present, so `npx shadcn add` works once the registry is reachable.
- The frontend bundle is about 520 kB (164 kB gzipped). Route-level code splitting is planned.
