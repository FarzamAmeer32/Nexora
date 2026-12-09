"""REST connector adapter against an in-process mock HTTP server."""
import httpx
import pytest

from app.integrations.base import ConnectorError
from app.integrations.rest_api import RestApiAdapter

ROWS = [{"invoiceNumber": f"INV-{i}", "amountDue": i * 100, "status": "unpaid"} for i in range(1, 13)]


def server(request: httpx.Request) -> httpx.Response:
    if request.headers.get("X-API-Key") != "k":
        return httpx.Response(401, json={"detail": "no"})
    if request.url.path == "/api/invoices":
        page = int(request.url.params.get("page", 1))
        size = int(request.url.params.get("page_size", 5))
        chunk = ROWS[(page - 1) * size: page * size]
        return httpx.Response(200, json={"data": chunk, "total": len(ROWS), "total_pages": -(-len(ROWS) // size)})
    if request.url.path == "/api/cursor":
        start = int(request.url.params.get("from", 0))
        nxt = f"http://api.local/api/cursor?from={start + 5}" if start + 5 < len(ROWS) else None
        return httpx.Response(200, json={"items": ROWS[start:start + 5], "links": {"next": nxt}})
    if request.url.path == "/api/plain":
        return httpx.Response(200, json=ROWS[:3])
    if request.url.path == "/api/html":
        return httpx.Response(200, text="<html></html>")
    if request.url.path == "/api/slow":
        raise httpx.ReadTimeout("slow", request=request)
    if request.url.path == "/api/boom":
        return httpx.Response(500)
    return httpx.Response(404)


def adapter(endpoints, *, key="k", transport=None):
    return RestApiAdapter(
        {"base_url": "http://api.local", "auth_type": "api_key", "api_key_header": "X-API-Key", "endpoints": endpoints},
        {"api_key": key}, timeout=2, transport=transport or httpx.MockTransport(server))


PAGED = {"name": "invoices", "path": "/api/invoices", "records_path": "data", "id_field": "invoiceNumber",
         "pagination": {"type": "page", "page_param": "page", "size_param": "page_size", "page_size": 5,
                        "total_pages_path": "total_pages", "total_path": "total"}}


def test_valid_credentials_connect():
    r = adapter([PAGED]).test_connection()
    assert r.ok and r.details["records_on_first_page"] == 5


def test_invalid_credentials():
    with pytest.raises(ConnectorError) as e:
        adapter([PAGED], key="wrong").test_connection()
    assert e.value.kind == "auth" and "401" in e.value.message


def test_page_pagination_and_discovery():
    a = adapter([PAGED])
    assert len(a.fetch_records("invoices", 100)) == 12
    assert len(a.fetch_records("invoices", 7)) == 7
    ds = a.discover()[0]
    assert ds.kind == "endpoint" and ds.record_count == 12 and ds.key_fields == ["invoiceNumber"]
    assert {f.name: f.type for f in ds.fields} == {"invoiceNumber": "string", "amountDue": "integer", "status": "string"}


def test_next_link_pagination():
    ep = {"name": "c", "path": "/api/cursor", "records_path": "items",
          "pagination": {"type": "next_link", "next_path": "links.next"}}
    assert [r["invoiceNumber"] for r in adapter([ep]).fetch_records("c", 100)] == [r["invoiceNumber"] for r in ROWS]


def test_next_link_to_other_host_refused():
    def evil(request):
        if request.headers.get("X-API-Key") != "k":
            return httpx.Response(401)
        return httpx.Response(200, json={"items": ROWS[:1], "next": "http://evil.example/steal"})
    ep = {"name": "c", "path": "/x", "records_path": "items", "pagination": {"type": "next_link"}}
    with pytest.raises(ConnectorError, match="another host"):
        adapter([ep], transport=httpx.MockTransport(evil)).fetch_records("c", 100)


def test_top_level_list_response():
    assert len(adapter([{"name": "p", "path": "/api/plain"}]).fetch_records("p", 10)) == 3


def test_timeout():
    with pytest.raises(ConnectorError) as e:
        adapter([{"name": "s", "path": "/api/slow"}]).fetch_records("s", 10)
    assert e.value.kind == "timeout"


def test_not_json_and_server_errors():
    with pytest.raises(ConnectorError, match="not valid JSON"):
        adapter([{"name": "h", "path": "/api/html"}]).fetch_records("h", 10)
    with pytest.raises(ConnectorError, match="HTTP 500"):
        adapter([{"name": "b", "path": "/api/boom"}]).fetch_records("b", 10)
    with pytest.raises(ConnectorError) as e:
        adapter([{"name": "n", "path": "/api/missing"}]).fetch_records("n", 10)
    assert e.value.kind == "not_found"


def test_wrong_records_path():
    with pytest.raises(ConnectorError, match="records path"):
        adapter([{**PAGED, "records_path": "rows"}]).fetch_records("invoices", 10)


def test_only_get_is_allowed():
    a = adapter([PAGED])
    with httpx.Client(transport=httpx.MockTransport(server)) as c:
        with pytest.raises(ConnectorError, match="read-only"):
            a._request(c, "POST", "/api/invoices")
        with pytest.raises(ConnectorError, match="relative"):
            a._request(c, "GET", "http://evil.example/x")


def test_unreachable_host():
    a = RestApiAdapter({"base_url": "http://127.0.0.1:1", "endpoints": [{"name": "x", "path": "/x"}]}, {}, timeout=2)
    with pytest.raises(ConnectorError) as e:
        a.test_connection()
    assert e.value.kind in ("unreachable", "timeout")


def test_unknown_endpoint():
    with pytest.raises(ConnectorError) as e:
        adapter([PAGED]).fetch_records("nope", 10)
    assert e.value.kind == "not_found"
