"""REST API connector adapter (read-only, GET only).

Endpoints are configured by an administrator as paths relative to the base URL.
Only GET is ever sent, absolute URLs in endpoint paths are rejected, redirects
are not followed, and every request has a timeout. Supports API key, bearer
token or no authentication, and page-number or next-link pagination.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from app.integrations.base import ConnectorError, DatasetInfo, TestResult, Timer, infer_fields, to_jsonable

ALLOWED_METHODS = frozenset({"GET"})
MAX_PAGES = 200


def _dig(data: Any, path: str | None) -> Any:
    if not path:
        return data
    for part in path.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


class RestApiAdapter:
    def __init__(self, settings: dict, secrets: dict, *, timeout: float = 10.0, sample_size: int = 200,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = (settings.get("base_url") or "").rstrip("/") + "/"
        self.auth_type = settings.get("auth_type") or "none"
        self.api_key_header = settings.get("api_key_header") or "X-API-Key"
        self.health_path = settings.get("health_path") or ""
        self.endpoints: list[dict] = settings.get("endpoints") or []
        self.secret = secrets.get("api_key") or secrets.get("token")
        self.timeout = timeout
        self.sample_size = sample_size
        self._transport = transport

    # -- HTTP -----------------------------------------------------------------
    def _headers(self) -> dict:
        headers = {"Accept": "application/json", "User-Agent": "nexora-connector/0.2"}
        if self.auth_type == "api_key" and self.secret:
            headers[self.api_key_header] = self.secret
        elif self.auth_type == "bearer" and self.secret:
            headers["Authorization"] = f"Bearer {self.secret}"
        return headers

    def _url(self, path: str) -> str:
        if urlparse(path).scheme or path.startswith("//"):
            raise ConnectorError("Endpoint paths must be relative to the base URL.", kind="invalid_config")
        url = urljoin(self.base_url, path.lstrip("/"))
        if urlparse(url).netloc != urlparse(self.base_url).netloc:
            raise ConnectorError("Endpoint paths must stay on the configured host.", kind="invalid_config")
        return url

    def _get(self, client: httpx.Client, path: str, params: dict | None = None) -> httpx.Response:
        return self._request(client, "GET", path, params)

    def _request(self, client: httpx.Client, method: str, path: str, params: dict | None = None) -> httpx.Response:
        if method.upper() not in ALLOWED_METHODS:
            raise ConnectorError(f"HTTP method {method} is not allowed. Connectors are read-only.", kind="invalid_config")
        try:
            resp = client.request(method.upper(), self._url(path), params=params)
        except httpx.TimeoutException:
            raise ConnectorError(f"The API did not respond within {self.timeout:g} seconds.", kind="timeout") from None
        except httpx.ConnectError:
            raise ConnectorError("Could not reach the API. Check the base URL.", kind="unreachable") from None
        except httpx.HTTPError:
            raise ConnectorError("The request to the API failed.", kind="unreachable") from None
        if resp.status_code in (401, 403):
            raise ConnectorError(f"The API rejected the credentials (HTTP {resp.status_code}).", kind="auth")
        if resp.status_code == 404:
            raise ConnectorError(f"The endpoint '{path}' was not found (HTTP 404).", kind="not_found")
        if resp.is_redirect:
            raise ConnectorError("The API answered with a redirect, which connectors do not follow.", kind="source_error")
        if resp.status_code >= 400:
            raise ConnectorError(f"The API returned an error (HTTP {resp.status_code}).", kind="source_error")
        return resp

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout, headers=self._headers(), follow_redirects=False,
                            transport=self._transport)

    @staticmethod
    def _json(resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError:
            raise ConnectorError("The API response is not valid JSON.", kind="source_error") from None

    # -- Adapter contract -------------------------------------------------------
    def test_connection(self) -> TestResult:
        if not self.endpoints and not self.health_path:
            raise ConnectorError("Add at least one endpoint before testing.", kind="invalid_config")
        with Timer() as t, self._client() as client:
            if self.endpoints:
                ep = self.endpoints[0]
                resp = self._get(client, ep["path"], self._page_params(ep, 1))
                records = self._extract(ep, self._json(resp))
                detail = {"endpoint": ep["name"], "status_code": resp.status_code, "records_on_first_page": len(records)}
            else:
                resp = self._get(client, self.health_path)
                detail = {"status_code": resp.status_code}
        return TestResult(ok=True, message=f"The API responded with HTTP {resp.status_code}.", latency_ms=t.ms,
                          details=detail)

    def discover(self) -> list[DatasetInfo]:
        out: list[DatasetInfo] = []
        with self._client() as client:
            for ep in self.endpoints:
                records, total = self._collect(client, ep, self.sample_size)
                fields = infer_fields(records, require_threshold=0.9)
                key = [ep["id_field"]] if ep.get("id_field") else []
                out.append(DatasetInfo(name=ep["name"], kind="endpoint", fields=fields, key_fields=key,
                                       record_count=total if total is not None else len(records)))
        return out

    def fetch_records(self, dataset: str, limit: int) -> list[dict]:
        ep = next((e for e in self.endpoints if e["name"] == dataset), None)
        if ep is None:
            raise ConnectorError(f"Endpoint '{dataset}' is not configured.", kind="not_found")
        with self._client() as client:
            records, _ = self._collect(client, ep, limit)
        return records

    # -- Helpers ----------------------------------------------------------------
    def _page_params(self, ep: dict, page: int) -> dict:
        pg = ep.get("pagination") or {}
        if pg.get("type") == "page":
            return {pg.get("page_param") or "page": page, pg.get("size_param") or "page_size": pg.get("page_size") or 50}
        return {}

    def _extract(self, ep: dict, body: Any) -> list[dict]:
        records = _dig(body, ep.get("records_path"))
        if records is None and isinstance(body, list):
            records = body
        if not isinstance(records, list):
            raise ConnectorError(
                f"Could not find a list of records in the response of '{ep['name']}'. Check the records path.",
                kind="source_error",
            )
        return [to_jsonable(r) for r in records if isinstance(r, dict)]

    def _collect(self, client: httpx.Client, ep: dict, limit: int) -> tuple[list[dict], int | None]:
        pg = ep.get("pagination") or {}
        ptype = pg.get("type") or "none"
        out: list[dict] = []
        total: int | None = None
        page = 1
        path: str | None = ep["path"]
        params: dict | None = self._page_params(ep, 1)
        for _ in range(MAX_PAGES):
            body = self._json(self._get(client, path, params))
            batch = self._extract(ep, body)
            out.extend(batch)
            if ptype == "page":
                if pg.get("total_path"):
                    t = _dig(body, pg["total_path"])
                    total = t if isinstance(t, int) else total
                total_pages = _dig(body, pg.get("total_pages_path") or "total_pages")
                if len(out) >= limit or not batch or (isinstance(total_pages, int) and page >= total_pages):
                    break
                page += 1
                params = self._page_params(ep, page)
            elif ptype == "next_link":
                nxt = _dig(body, pg.get("next_path") or "next")
                if len(out) >= limit or not nxt or not isinstance(nxt, str):
                    break
                parsed = urlparse(nxt)
                if parsed.netloc and parsed.netloc != urlparse(self.base_url).netloc:
                    raise ConnectorError("The API's next-page link points to another host.", kind="source_error")
                path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
                base_path = urlparse(self.base_url).path
                if base_path != "/" and path.startswith(base_path):
                    path = path[len(base_path):]
                params = None
            else:
                break
        return out[:limit], total
