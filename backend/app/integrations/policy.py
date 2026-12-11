"""Outbound connection policy for connectors.

Checked every time an adapter is built, so it applies to test, discover, sync,
preview and every MCP tool call:

- Allowed hosts: when CONNECTOR_ALLOWED_HOSTS is set, a connector may only reach a
  listed name, a *.suffix wildcard, or an address inside a listed CIDR range.
- Blocked addresses: cloud metadata endpoints are refused whatever the list says.
- TLS: outside development and test, PostgreSQL must use sslmode require or stricter,
  MongoDB must use TLS, and REST APIs must use https.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.core.config import get_settings
from app.db.models import ConnectorType
from app.integrations.base import ConnectorError

# Instance metadata services hand out cloud credentials; a connector must never reach them.
BLOCKED_NETWORKS = [ipaddress.ip_network(n) for n in (
    "169.254.0.0/16", "fe80::/10", "100.100.100.200/32", "fd00:ec2::254/128",
)]
STRICT_SSLMODES = {"require", "verify-ca", "verify-full"}


def target_host(ctype: ConnectorType, settings: dict) -> str:
    if ctype == ConnectorType.rest_api:
        return (urlparse(settings.get("base_url") or "").hostname or "").lower()
    return str(settings.get("host") or "").strip().lower().strip("[]")


def _resolve(host: str) -> list[ipaddress._BaseAddress]:
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return []  # Unresolvable: the connection itself will fail with a clear message.
    out = []
    for info in infos:
        try:
            out.append(ipaddress.ip_address(info[4][0].split("%")[0]))
        except ValueError:
            continue
    return out


def _allowed(host: str, addresses: list, entries: list[str]) -> bool:
    for entry in entries:
        if entry.startswith("*."):
            if host.endswith(entry[1:]) and host != entry[2:]:
                return True
            continue
        if "/" in entry or _is_ip(entry):
            try:
                net = ipaddress.ip_network(entry, strict=False)
            except ValueError:
                continue
            if addresses and all(a in net for a in addresses):
                return True
            continue
        if host == entry:
            return True
    return False


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def check_tls(ctype: ConnectorType, settings: dict) -> None:
    if not get_settings().tls_required:
        return
    if ctype == ConnectorType.postgres and (settings.get("sslmode") or "prefer") not in STRICT_SSLMODES:
        raise ConnectorError("Encrypted connections are required: set SSL mode to require, verify-ca or verify-full.",
                             kind="policy")
    if ctype == ConnectorType.mongodb and not settings.get("tls"):
        raise ConnectorError("Encrypted connections are required: turn on TLS for this MongoDB connector.",
                             kind="policy")
    if ctype == ConnectorType.rest_api and urlparse(settings.get("base_url") or "").scheme != "https":
        raise ConnectorError("Encrypted connections are required: the API base URL must start with https://.",
                             kind="policy")


def check_host(ctype: ConnectorType, settings: dict) -> None:
    host = target_host(ctype, settings)
    if not host:
        raise ConnectorError("No host is configured for this connector.", kind="invalid_config")
    addresses = _resolve(host)
    if any(a in net for a in addresses for net in BLOCKED_NETWORKS if a.version == net.version):
        raise ConnectorError(f"Connections to {host} are blocked: it resolves to a cloud metadata address.",
                             kind="policy")
    entries = get_settings().allowed_host_list
    if entries and not _allowed(host, addresses, entries):
        raise ConnectorError(f"{host} is not on the list of hosts connectors may reach (CONNECTOR_ALLOWED_HOSTS). "
                             "Ask the person who runs Nexora to add it.", kind="policy")


def check_connection_policy(ctype: ConnectorType, settings: dict) -> None:
    check_tls(ctype, settings)
    check_host(ctype, settings)
