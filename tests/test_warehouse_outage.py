"""Warehouse outages are 503; rejected queries and application bugs stay 500."""
from __future__ import annotations

import io
import threading
import uuid
from email.message import Message
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError, URLError

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, repo  # registers routers; import before dashboard
from services.api import dashboard

ENDPOINTS = ("measurements", "references", "statistics", "capability", "gauge")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("OPTITRACE_API_TOKEN", "test")
    monkeypatch.setenv("OPTITRACE_API_ROLES", "viewer")
    monkeypatch.delenv("OPTITRACE_API_FACTORY_IDS", raising=False)
    monkeypatch.setattr(dashboard, "_instrument", lambda *args: {"factory_code": "F01"})
    monkeypatch.setattr(dashboard, "_pg", lambda *args, **kwargs: [])
    app.dependency_overrides[repo] = object
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.pop(repo)


def get(client, endpoint):
    return client.get(f"/dashboard/instruments/{uuid.uuid4()}/{endpoint}",
                      params={"metric_code": "optical_transmission", "recipe_id": "R01"},
                      headers={"Authorization": "Bearer test"})


def http_error(status, code=None):
    headers = Message()
    if code:
        headers["X-ClickHouse-Exception-Code"] = code
    return HTTPError("http://warehouse", status, "error", headers, io.BytesIO())


def fail_with(monkeypatch, exc):
    def broken(*args, **kwargs):
        raise exc
    monkeypatch.setattr(dashboard, "urlopen", broken)


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("exc", [
    URLError(ConnectionRefusedError()), TimeoutError(), ConnectionResetError(),
    IncompleteRead(b""), http_error(503), http_error(500, "159"), http_error(500, "202")],
    ids=["refused", "timeout", "reset", "truncated", "http503", "query_timeout", "overloaded"])
def test_warehouse_outage_is_503(client, monkeypatch, endpoint, exc):
    fail_with(monkeypatch, exc)
    response = get(client, endpoint)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"


@pytest.mark.parametrize("endpoint", ENDPOINTS)
@pytest.mark.parametrize("exc", [http_error(400, "62"), http_error(404, "60"),
                                 http_error(500), KeyError("bug")],
                         ids=["syntax", "unknown_table", "unclassified", "application_bug"])
def test_bugs_and_rejected_queries_stay_500(client, monkeypatch, endpoint, exc):
    fail_with(monkeypatch, exc)
    response = get(client, endpoint)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"


def test_real_refused_connection_is_503(client, monkeypatch):
    # Bind then release a port so the connection is really refused.
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.server_close()
    monkeypatch.setenv("OPTITRACE_CLICKHOUSE_URL", f"http://127.0.0.1:{port}")
    assert get(client, "measurements").status_code == 503


def test_real_rejected_query_is_500(client, monkeypatch):
    class Reject(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(400)
            self.send_header("X-ClickHouse-Exception-Code", "62")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Reject)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("OPTITRACE_CLICKHOUSE_URL", f"http://127.0.0.1:{server.server_address[1]}")
        assert get(client, "measurements").status_code == 500
    finally:
        server.shutdown()
        server.server_close()
