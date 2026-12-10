"""Reproducible development seed. Safe to run repeatedly (idempotent).

Creates one organization, one administrator, one manager, the three MVP
connectors, the MVP ontology (Customer, Order, Invoice) and the
"High-value customers with unpaid invoices" workflow. It creates no
fake connection statuses or metrics.

Connectors start "not configured". When SEED_DEMO_CONNECTORS=true and the
CUSTOMERS_DB_*, ORDERS_MONGO_* and INVOICE_API_* settings are present, the
connectors are pre-filled with those settings and left "untested", so an
administrator still has to run Test connection.

Usage:  python -m scripts.seed
"""
import logging
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import ConnectorConfig, ConnectorStatus, ConnectorType, Organization, Role, User
from app.db.session import get_sessionmaker
from app.modules.audit.service import record_event
from app.modules.connectors.service import apply_config
from app.modules.ontology.service import ensure_default_ontology
from app.modules.workflows.service import ensure_default_workflows

log = logging.getLogger("nexora.seed")

ORG_SLUG = "nexora-demo"

CONNECTORS = [
    ("Customer database", ConnectorType.postgres,
     "PostgreSQL source holding customer records, identifiers and business information."),
    ("Order store", ConnectorType.mongodb,
     "MongoDB source holding customer orders, order identifiers and purchase amounts."),
    ("Invoice service", ConnectorType.rest_api,
     "REST API exposing invoice records, amounts and payment status."),
]


def demo_connector_config(settings, ctype: ConnectorType) -> tuple[dict, dict] | None:
    """Connection settings for the local demo sources, from the environment."""
    def secret(v):
        return v.get_secret_value() if v is not None else None

    if ctype == ConnectorType.postgres and settings.customers_db_host and settings.customers_db_name:
        return ({"host": settings.customers_db_host, "port": settings.customers_db_port,
                 "database": settings.customers_db_name, "username": settings.customers_db_user,
                 "schema": settings.customers_db_schema, "sslmode": "disable", "timeout_seconds": 10},
                {"password": secret(settings.customers_db_password)})
    if ctype == ConnectorType.mongodb and settings.orders_mongo_host and settings.orders_mongo_db:
        return ({"host": settings.orders_mongo_host, "port": settings.orders_mongo_port,
                 "database": settings.orders_mongo_db, "username": settings.orders_mongo_user,
                 "auth_source": settings.orders_mongo_db, "tls": False, "timeout_seconds": 10},
                {"password": secret(settings.orders_mongo_password)})
    if ctype == ConnectorType.rest_api and settings.invoice_api_base_url:
        return ({"base_url": settings.invoice_api_base_url.rstrip("/"), "auth_type": "api_key",
                 "api_key_header": "X-API-Key", "health_path": "/health", "timeout_seconds": 10,
                 "endpoints": [{"name": "invoices", "path": "/api/invoices", "method": "GET",
                                "records_path": "data", "id_field": "invoiceNumber",
                                "pagination": {"type": "page", "page_param": "page", "size_param": "page_size",
                                               "page_size": 5, "total_pages_path": "total_pages",
                                               "total_path": "total", "next_path": None}}]},
                {"api_key": secret(settings.invoice_api_key)})
    return None


def seed() -> dict:
    settings = get_settings()
    if settings.app_env == "production":
        raise SystemExit("Refusing to run the development seed with APP_ENV=production.")

    db = get_sessionmaker()()
    created: list[str] = []
    try:
        org = db.scalar(select(Organization).where(Organization.slug == ORG_SLUG))
        if org is None:
            org = Organization(
                name="Nexora Demo Organization", slug=ORG_SLUG, workspace_code="NXR-DEMO-001",
                settings={"timezone": "Asia/Karachi", "currency": "PKR", "date_format": "DD MMM YYYY"},
            )
            db.add(org)
            db.flush()
            created.append("organization")

        users = [
            (settings.seed_admin_email, "Ayesha Khan", Role.admin, settings.seed_admin_password.get_secret_value()),
            (settings.seed_manager_email, "Bilal Ahmed", Role.manager, settings.seed_manager_password.get_secret_value()),
        ]
        for email, name, role, password in users:
            if db.scalar(select(User).where(User.email == email)) is None:
                db.add(User(organization_id=org.id, email=email, full_name=name, role=role,
                            password_hash=hash_password(password)))
                created.append(f"user:{role.value}")

        for name, ctype, desc in CONNECTORS:
            exists = db.scalar(select(ConnectorConfig).where(
                ConnectorConfig.organization_id == org.id, ConnectorConfig.name == name))
            if exists is None:
                db.add(ConnectorConfig(organization_id=org.id, name=name, type=ctype, description=desc,
                                       settings={}, status=ConnectorStatus.not_configured,
                                       status_message="Connection settings have not been provided yet."))
                created.append(f"connector:{ctype.value}")

        if settings.seed_demo_connectors:
            db.flush()
            for name, ctype, _ in CONNECTORS:
                c = db.scalar(select(ConnectorConfig).where(
                    ConnectorConfig.organization_id == org.id, ConnectorConfig.name == name))
                demo = demo_connector_config(settings, ctype)
                if c is not None and c.status == ConnectorStatus.not_configured and demo is not None:
                    apply_config(c, *demo)
                    created.append(f"connector-config:{ctype.value}")

        created += ensure_default_ontology(db, org.id)
        created += ensure_default_workflows(db, org.id)

        db.flush()
        if created:
            record_event(db, org_id=org.id, actor_label="system", action="system.seed",
                         details={"created": created}, commit=False)
        db.commit()
        return {"organization": org.slug, "created": created}
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    result = seed()
    print(f"Seed complete: org={result['organization']} created={result['created'] or 'nothing (already seeded)'}")
    sys.exit(0)
