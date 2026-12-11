"""Manage people in a deployment from the command line.

  python -m scripts.users list
  NEW_USER_PASSWORD='...' python -m scripts.users add --email a@b.example --name "Full Name" --role manager [--org slug]
  NEW_USER_PASSWORD='...' python -m scripts.users reset-password --email a@b.example
  python -m scripts.users disable --email a@b.example     (also signs out all their sessions)
  python -m scripts.users enable --email a@b.example
  python -m scripts.users unlock --email a@b.example

Passwords come from the NEW_USER_PASSWORD environment variable, never the command line.
"""
import argparse
import os
import sys

from sqlalchemy import func, select

from app.core.security import hash_password
from app.db.models import Organization, Role, User
from app.db.session import get_sessionmaker
from app.modules.audit.service import record_event
from app.modules.auth.service import revoke_all_for_user
from scripts.bootstrap import check_password


def _user(db, email: str) -> User:
    u = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if u is None:
        raise SystemExit(f"No user with email {email}.")
    return u


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    add = sub.add_parser("add")
    add.add_argument("--email", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--role", choices=[r.value for r in Role], required=True)
    add.add_argument("--org", help="organization slug (default: the only organization)")
    for name in ("reset-password", "disable", "enable", "unlock"):
        sp = sub.add_parser(name)
        sp.add_argument("--email", required=True)
    a = p.parse_args(argv)

    db = get_sessionmaker()()
    try:
        if a.cmd == "list":
            for u in db.scalars(select(User).order_by(User.email)).all():
                state = "active" if u.is_active else "disabled"
                print(f"{u.email:40} {u.role.value:8} {state:9} last sign-in: {u.last_login_at or 'never'}")
            return 0
        if a.cmd == "add":
            orgs = db.scalars(select(Organization)).all()
            org = next((o for o in orgs if o.slug == a.org), None) if a.org else (orgs[0] if len(orgs) == 1 else None)
            if org is None:
                raise SystemExit("Pass --org with the organization slug.")
            if db.scalar(select(User).where(func.lower(User.email) == a.email.lower())):
                raise SystemExit(f"{a.email} already exists.")
            password = check_password(os.environ.get("NEW_USER_PASSWORD"))
            u = User(organization_id=org.id, email=a.email, full_name=a.name, role=Role(a.role),
                     password_hash=hash_password(password))
            db.add(u)
            db.flush()
            action, details = "user.create", {"email": a.email, "role": a.role}
        else:
            u = _user(db, a.email)
            org = db.get(Organization, u.organization_id)
            if a.cmd == "reset-password":
                u.password_hash = hash_password(check_password(os.environ.get("NEW_USER_PASSWORD")))
                revoke_all_for_user(db, u.id, "password_reset")
            elif a.cmd == "disable":
                u.is_active = False
                revoke_all_for_user(db, u.id, "user_disabled")
            elif a.cmd == "enable":
                u.is_active = True
            elif a.cmd == "unlock":
                u.locked_until, u.failed_login_count = None, 0
            action, details = f"user.{a.cmd.replace('-', '_')}", {"email": u.email}
        record_event(db, org_id=org.id, actor_label="system (command line)", action=action, target_type="user",
                     target_id=str(u.id), details=details, commit=False)
        db.commit()
        print(f"Done: {a.cmd} {details['email']}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
