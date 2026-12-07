"""Reproducible development seed. Safe to run repeatedly (idempotent).

Creates one organization, one administrator, one manager and the three
MVP connectors in an honest "not configured" state. It creates no fake
connection statuses or metrics.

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
