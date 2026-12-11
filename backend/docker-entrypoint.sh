#!/bin/sh
set -e
echo "Running database migrations..."
alembic upgrade head
if [ "${SEED_ON_START:-false}" = "true" ]; then
  echo "Seeding development data..."
  python -m scripts.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
