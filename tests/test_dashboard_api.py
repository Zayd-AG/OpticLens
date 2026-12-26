"""Phase 5 API bounds, scope and durable job rules."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, principal, Principal, repo
from services.api.dashboard import _window, _page, _codes, ingestion, statistics
from services.api import dashboard
from services.api.jobs import JobRequest


def test_time_window_bounds():
    now=datetime.now(timezone.utc)
    assert _window(now-timedelta(days=1),now)[0].endswith("+00:00")
    with pytest.raises(ValueError):
        _window(now,now)
    with pytest.raises(ValueError):
        _window(now-timedelta(days=4000),now)
    with pytest.raises(ValueError):
        _window(datetime(2025,1,1),now)


def test_bounded_page():
    result=_page([{"id":1},{"id":2},{"id":3}],2,0)
    assert len(result.items)==2 and result.has_more


def test_job_window_validation():
    base=datetime(2025,1,1,tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        JobRequest(start=base,baseline_end=base,end=base+timedelta(days=1),method="hybrid")
    with pytest.raises(ValueError):
        JobRequest(start=base,baseline_end=base+timedelta(days=1),end=base+timedelta(days=32),method="hybrid")


def test_auth_and_input_validation(monkeypatch):
    monkeypatch.setenv("OPTITRACE_API_TOKEN","test-token")
    monkeypatch.setenv("OPTITRACE_POSTGRES_DSN","postgresql://invalid")
    client=TestClient(app)
    assert client.get("/dashboard/instruments").status_code==401
    assert client.get("/dashboard/instruments",headers={"Authorization":"Bearer wrong"}).status_code==401
    assert client.get("/dashboard/instruments?limit=501",headers={"Authorization":"Bearer test-token"}).status_code==422
    assert client.get("/dashboard/instruments?offset=-1",headers={"Authorization":"Bearer test-token"}).status_code==422
    assert client.get("/dashboard/instruments?offset=10001",headers={"Authorization":"Bearer test-token"}).status_code==422
    assert client.post("/investigations/"+str(uuid.uuid4())+"/jobs",json={"start":"2025-01-01T00:00:00Z","baseline_end":"2025-01-01T00:00:00Z","end":"2025-01-02T00:00:00Z","method":"hybrid"},headers={"Authorization":"Bearer test-token","Idempotency-Key":"x"}).status_code==422
    monkeypatch.setenv("OPTITRACE_API_ROLES","viewer")
    assert client.patch("/maintenance-tasks/"+str(uuid.uuid4()),json={"status":"approved","expected_version":1},headers={"Authorization":"Bearer test-token"}).status_code==403


def test_scoped_factory_mapping_cannot_fall_back_to_global(monkeypatch):
    monkeypatch.setattr(dashboard,"_pg",lambda *args: [])
    with pytest.raises(Exception,match="no registered factories"):
        _codes(object(),[str(uuid.uuid4())])


def test_ingestion_outage_is_explicitly_unavailable(monkeypatch):
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs: (_ for _ in ()).throw(TimeoutError()))
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=ingestion(caller=caller,db=object())
    assert result["warehouse"]["status"]=="unavailable"
    assert result["warehouse"]["attempts"] is None
    assert result["stream_lag"]["status"]=="unavailable"


def test_empty_statistical_cohort(monkeypatch):
    """A warehouse with no matching observations must not invent a chart."""
    from services.api.dashboard import statistics
    monkeypatch.setattr(dashboard,"_instrument",lambda *args: {"id":str(uuid.uuid4()),"factory_code":"F901"})
    monkeypatch.setattr(dashboard,"_pg",lambda *args: [])
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs: [])
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=statistics(uuid.uuid4(),"optical_transmission",caller=caller,db=object())
    assert result["n"]==0
    assert result["control"] is None


def test_empty_statistical_cohort_is_explicit(monkeypatch):
    monkeypatch.setattr(dashboard,"_instrument",lambda *args: {"factory_code":"F901"})
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs: [])
    monkeypatch.setattr(dashboard,"_pg",lambda *args,**kwargs: [])
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=statistics(uuid.uuid4(),metric_code="optical_transmission",caller=caller,db=object())
    assert result["n"]==0 and result["control"] is None
    assert result["limitations"]
