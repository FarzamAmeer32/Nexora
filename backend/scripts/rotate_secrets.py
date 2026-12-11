"""Re-encrypt every stored connector secret with the current CONNECTOR_SECRET_KEY.

Key rotation, step by step:
  1. Set CONNECTOR_SECRET_KEY to a new random value and move the old one to
     CONNECTOR_SECRET_KEY_PREVIOUS. Restart: everything still decrypts.
  2. Run:  python -m scripts.rotate_secrets
  3. Remove CONNECTOR_SECRET_KEY_PREVIOUS and restart.

Safe to run repeatedly. Prints counts only, never secret values.
"""
import logging
import sys

from sqlalchemy import select

from app.core.crypto import rotate_token
from app.core.errors import AppError
from app.db.models import ConnectorConfig
from app.db.session import get_sessionmaker
from app.modules.audit.service import record_event

log = logging.getLogger("nexora.rotate")


def rotate() -> tuple[int, int]:
    db = get_sessionmaker()()
    rotated = failed = 0
    try:
        for c in db.scalars(select(ConnectorConfig).where(ConnectorConfig.encrypted_secret.is_not(None))).all():
            try:
                c.encrypted_secret = rotate_token(c.encrypted_secret)
                rotated += 1
            except AppError:
                failed += 1
                log.error("Connector %s (%s): secret could not be decrypted with any configured key.", c.name, c.id)
        orgs = {c.organization_id for c in db.scalars(select(ConnectorConfig)).all()}
        for org_id in orgs:
            record_event(db, org_id=org_id, action="connector.secrets_rotated", actor_label="system",
                         details={"rotated": rotated, "failed": failed}, commit=False)
        db.commit()
    finally:
        db.close()
    return rotated, failed


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ok, bad = rotate()
    print(f"Re-encrypted {ok} connector secret(s); {bad} could not be decrypted.")
    sys.exit(1 if bad else 0)
