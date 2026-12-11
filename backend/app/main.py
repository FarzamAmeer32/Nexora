from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.mcp.server import BearerContextApp, build_server
from app.modules.agent.router import router as agent_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.connectors.router import router as connectors_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.governance.router import router as governance_router
from app.modules.health.router import router as health_router
from app.modules.ontology.router import router as ontology_router
from app.modules.organizations.router import router as org_router
from app.modules.schema_registry.router import router as schema_router
from app.modules.semantic.router import router as semantic_router
from app.modules.workflows.router import router as workflows_router

log = logging.getLogger("nexora.http")


class _ExactPath:
    """ASGI adapter that serves a mounted sub-application on its bare prefix."""

    def __init__(self, app, prefix: str):
        self.app, self.prefix = app, prefix

    async def __call__(self, scope, receive, send):
        await self.app({**scope, "path": "/", "root_path": scope.get("root_path", "") + self.prefix}, receive, send)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.is_production:
        problems = settings.production_problems()
        if problems:
            raise RuntimeError("Refusing to start in production: " + " ".join(problems))

    # The MCP server is also served over Streamable HTTP at /mcp for external MCP clients.
    # A session manager can only run once, so each application start builds a fresh one.
    mcp_http = BearerContextApp() if settings.mcp_http_enabled else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if mcp_http is None:
            yield
            return
        server = build_server()
        mcp_http.app = server.streamable_http_app(streamable_http_path="/", stateless_http=True,
                                                  json_response=True, host="0.0.0.0")
        async with server.session_manager.run():
            yield
        mcp_http.app = None

    docs = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="Nexora API", version=settings.app_version, lifespan=lifespan,
                  description="Enterprise AI Context & Integration Layer: control plane API", **docs)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = int((time.perf_counter() - start) * 1000)
        response.headers["x-request-id"] = request_id
        response.headers.setdefault("x-content-type-options", "nosniff")
        response.headers.setdefault("referrer-policy", "no-referrer")
        response.headers.setdefault("cache-control", "no-store")
        if settings.is_production:
            response.headers.setdefault("strict-transport-security", "max-age=31536000; includeSubDomains")
        log.info("%s %s -> %s in %sms rid=%s", request.method, request.url.path, response.status_code, elapsed, request_id)
        return response

    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    for r in (health_router, auth_router, org_router, dashboard_router, connectors_router, schema_router,
              ontology_router, semantic_router, audit_router, agent_router, workflows_router, governance_router):
        api.include_router(r)
    app.include_router(api)
    if mcp_http is not None:
        app.mount("/mcp", mcp_http)

        # Also answer on "/mcp" itself, so clients configured without a trailing slash are not redirected.
        app.router.routes.append(Route("/mcp", endpoint=_ExactPath(mcp_http, "/mcp"),
                                       methods=["GET", "POST", "DELETE"], include_in_schema=False))
    return app


app = create_app()
