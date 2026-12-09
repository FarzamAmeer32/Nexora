import logging
import time
import uuid

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.connectors.router import router as connectors_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.health.router import router as health_router
from app.modules.ontology.router import router as ontology_router
from app.modules.organizations.router import router as org_router
from app.modules.schema_registry.router import router as schema_router
from app.modules.semantic.router import router as semantic_router

log = logging.getLogger("nexora.http")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Nexora API", version=settings.app_version,
                  description="Enterprise AI Context & Integration Layer: control plane API")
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
        log.info("%s %s -> %s in %sms rid=%s", request.method, request.url.path, response.status_code, elapsed, request_id)
        return response

    install_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    for r in (health_router, auth_router, org_router, dashboard_router, connectors_router, schema_router,
              ontology_router, semantic_router, audit_router):
        api.include_router(r)
    app.include_router(api)
    return app


app = create_app()
