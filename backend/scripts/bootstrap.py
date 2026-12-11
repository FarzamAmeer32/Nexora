"""Create a client's organization and first administrator in a production deployment.

Safe to run again: existing records are left as they are. Passwords are read from
the environment, never from the command line (which would leave them in shell history).

Usage (inside the backend container):
    BOOTSTRAP_ADMIN_PASSWORD='...' python -m scripts.bootstrap \\
        --org-name "Acme Traders" --admin-email it@acme.example --admin-name "Acme IT"

Add more people later with:  python -m scripts.users add --email ... --name ... --role manager
"""
import argparse
import os
import re
import secrets
import sys

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.models import ConnectorConfig, ConnectorStatus, Organization, Role, User
from app.db.session import get_sessionmaker
from app.modules.audit.service import record_event
from app.modules.ontology.service import ensure_default_ontology
from app.modules.workflows.service import ensure_default_workflows
from scripts.seed import CONNECTORS

MIN_PASSWORD = 12


def check_password(password: str | None) -> str:
    if not password or len(password) < MIN_PASSWORD:
        raise SystemExit(f"Set a password of at least {MIN_PASSWORD} characters in the environment variable.")
    if password.lower() == password or not re.search(r"\d", password):
        raise SystemExit("Use upper- and lower-case letters and at least one digit in the password.")
    return password


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "org"


def bootstrap(org_name: str, admin_email: str, admin_name: str, password: str, timezone: str, currency: str) -> list[str]:
    db = get_sessionmaker()()
    created: list[str] = []
    try:
        slug = slugify(org_name)
        org = db.scalar(select(Organization).where(Organization.slug == slug))
        if org is None:
            org = Organization(name=org_name, slug=slug, workspace_code=f"NXR-{secrets.token_hex(3).upper()}",
                               settings={"timezone": timezone, "currency": currency, "date_format": "DD MMM YYYY"})
            db.add(org)
            db.flush()
            created.append("organization")
        if db.scalar(select(User).where(func.lower(User.email) == admin_email.lower())) is None:
            db.add(User(organization_id=org.id, email=admin_email, full_name=admin_name, role=Role.admin,
                        password_hash=hash_password(password)))
            created.append("user:admin")
        for name, ctype, desc in CONNECTORS:
            if db.scalar(select(ConnectorConfig).where(ConnectorConfig.organization_id == org.id,
                                                       ConnectorConfig.name == name)) is None:
                db.add(ConnectorConfig(organization_id=org.id, name=name, type=ctype, description=desc, settings={},
                                       status=ConnectorStatus.not_configured,
                                       status_message="Connection settings have not been provided yet."))
                created.append(f"connector:{ctype.value}")
        db.flush()
        created += ensure_default_ontology(db, org.id)
        created += ensure_default_workflows(db, org.id)
        if created:
            record_event(db, org_id=org.id, actor_label="system", action="system.bootstrap",
                         details={"created": created}, commit=False)
        db.commit()
        return created
    finally:
        db.close()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--org-name", required=True)
    p.add_argument("--admin-email", required=True)
    p.add_argument("--admin-name", required=True)
    p.add_argument("--timezone", default="Asia/Karachi")
    p.add_argument("--currency", default="PKR")
    a = p.parse_args(argv)
    password = check_password(os.environ.get("BOOTSTRAP_ADMIN_PASSWORD"))
    created = bootstrap(a.org_name, a.admin_email, a.admin_name, password, a.timezone, a.currency)
    print(f"Bootstrap complete: created {', '.join(created) if created else 'nothing (already set up)'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
