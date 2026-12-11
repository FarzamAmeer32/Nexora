"""Builds the right adapter for a connector configuration."""
from __future__ import annotations

from app.core.config import get_settings
from app.core.crypto import decrypt_secrets
from app.db.models import ConnectorConfig, ConnectorType
from app.integrations.base import Adapter
from app.integrations.mongodb import MongoAdapter
from app.integrations.policy import check_connection_policy
from app.integrations.postgres import PostgresAdapter
from app.integrations.rest_api import RestApiAdapter


def build_adapter(connector: ConnectorConfig) -> Adapter:
    s = get_settings()
    secrets = decrypt_secrets(connector.encrypted_secret)
    settings = connector.settings or {}
    timeout = float(settings.get("timeout_seconds") or s.connector_timeout_seconds)
    if connector.type == ConnectorType.postgres:
        return PostgresAdapter(settings, secrets, timeout=timeout)
    if connector.type == ConnectorType.mongodb:
        return MongoAdapter(settings, secrets, timeout=timeout, sample_size=s.discovery_sample_size)
    if connector.type == ConnectorType.rest_api:
        return RestApiAdapter(settings, secrets, timeout=timeout, sample_size=s.discovery_sample_size)
    raise ValueError(f"Unknown connector type {connector.type}")


# Indirection so tests can swap in a fake adapter.
adapter_factory = build_adapter


def get_adapter(connector: ConnectorConfig) -> Adapter:
    """Build the adapter after checking the outbound connection policy (allowed hosts, TLS)."""
    check_connection_policy(connector.type, connector.settings or {})
    return adapter_factory(connector)
