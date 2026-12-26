"""Phase 5 API bounds, scope and durable job rules."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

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
    for method in ("fixed_summary_llm", "tool_calling_llm"):
        response=client.post("/investigations/"+str(uuid.uuid4())+"/agent-report",
            json={"start":"2025-01-01T00:00:00Z","baseline_end":"2025-01-02T00:00:00Z",
                  "end":"2025-01-03T00:00:00Z","method":method},
            headers={"Authorization":"Bearer test-token"})
        assert response.status_code==422
    monkeypatch.setenv("OPTITRACE_API_ROLES","viewer")
    assert client.patch("/maintenance-tasks/"+str(uuid.uuid4()),json={"status":"approved","expected_version":1},headers={"Authorization":"Bearer test-token"}).status_code==403


def test_scoped_factory_mapping_cannot_fall_back_to_global(monkeypatch):
    monkeypatch.setattr(dashboard,"_pg",lambda *args: [])
    with pytest.raises(Exception,match="no registered factories"):
        _codes(object(),[str(uuid.uuid4())])


def test_ingestion_outage_is_http_failure_and_logged(monkeypatch,caplog):
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs: (_ for _ in ()).throw(TimeoutError()))
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    with pytest.raises(HTTPException) as error:
        ingestion(caller=caller,db=object())
    assert error.value.status_code==503
    assert "TimeoutError" in caplog.text


def test_ingestion_programming_error_is_not_reported_as_warehouse_outage(monkeypatch):
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs: (_ for _ in ()).throw(ValueError("query bug")))
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    with pytest.raises(ValueError,match="query bug"):
        ingestion(caller=caller,db=object())


def test_ingestion_default_window_coalesces_cache_keys(monkeypatch):
    seen=[]
    monkeypatch.setattr(dashboard.time,"time",lambda:1800000001.0)
    monkeypatch.setattr(dashboard,"_ingestion_data",lambda *args: seen.append(args) or {"status":"available"})
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    ingestion(caller=caller,db=object())
    ingestion(caller=caller,db=object())
    assert seen[0]==seen[1]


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


def test_statistical_analysis_refuses_silent_1000_row_truncation(monkeypatch):
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901"})
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:[{"value":94}]*1001)
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=statistics(uuid.uuid4(),"optical_transmission",caller=caller,db=object())
    assert result["status"]=="bounded_cohort" and result["points"]==[]
    assert result["control"] is None


def test_capability_needs_readings_after_recorded_baseline(monkeypatch):
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901"})
    rows=[{"value":9+(i%2)*2,"device_time":f"2026-01-01 00:{i:02d}:00",
           "unit":"percent","recipe_id":"R"} for i in range(40)]
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:rows)
    monkeypatch.setattr(dashboard,"_pg",lambda db,query,params=():
        [{"lower_limit":0,"upper_limit":20}] if "product_specifications" in query else
        [{"baseline_end":"2026-01-01T01:00:00"}])
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=dashboard.process_capability(uuid.uuid4(),"optical_transmission",caller=caller,db=object())
    assert result["status"]=="insufficient_evidence" and result["capability"] is None
    assert "after the stable baseline" in result["reason"]


def test_capability_long_window_is_explicitly_unsupported(monkeypatch):
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901"})
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    rows=[{"value":9+(i%2)*2,"device_time":(start+timedelta(minutes=i)).isoformat(),
           "unit":"percent","recipe_id":"R"} for i in range(101)]
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:rows)
    monkeypatch.setattr(dashboard,"_pg",lambda db,query,params=():
        [{"lower_limit":0,"upper_limit":20}] if "product_specifications" in query else
        [{"baseline_end":(start+timedelta(minutes=40)).isoformat()}])
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=dashboard.process_capability(uuid.uuid4(),"optical_transmission",caller=caller,db=object())
    assert result["status"]=="unsupported_scope" and result["capability"] is None


def test_gauge_limit_and_temporally_distant_agreement_are_withheld(monkeypatch):
    left,right=uuid.uuid4(),uuid.uuid4()
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901","factory_id":"factory"})
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:[{"value":1}]*5001)
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    assert dashboard.gauge(left,"optical_transmission",caller=caller,db=object())["status"]=="bounded_cohort"
    base=datetime(2026,1,1,tzinfo=timezone.utc)
    distant=[]
    for n in range(3):
        distant += [{"instrument_id":str(left),"product_id":f"P{n}","value":94,
                     "device_time":base.isoformat(),"unit":"percent"},
                    {"instrument_id":str(right),"product_id":f"P{n}","value":94.1,
                     "device_time":(base+timedelta(days=1)).isoformat(),"unit":"percent"}]
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:distant)
    result=dashboard.agreement(left,right,"optical_transmission",caller=caller,db=object())
    assert result["status"]=="insufficient_pairs" and result["excluded_temporally_distant"]==3
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:distant*1667)
    assert dashboard.agreement(left,right,"optical_transmission",caller=caller,db=object())["status"]=="bounded_cohort"


def test_matched_agreement_rejects_same_canonical_instrument(monkeypatch):
    instrument=uuid.uuid4()
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901","factory_id":"factory"})
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:pytest.fail("self-comparison must not query measurements"))
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=dashboard.agreement(instrument,instrument,"optical_transmission",caller=caller,db=object())
    assert result["status"]=="insufficient_peer" and result["result"] is None and result["n"]==0


def test_matched_agreement_preserves_distinct_peer_statistics(monkeypatch):
    left,right=uuid.uuid4(),uuid.uuid4()
    monkeypatch.setattr(dashboard,"_instrument",lambda *args:{"factory_code":"F901","factory_id":"factory"})
    base=datetime(2026,1,1,tzinfo=timezone.utc)
    rows=[]
    for n in range(3):
        rows.extend([{"instrument_id":str(left),"product_id":f"P{n}","value":94+n,
                      "device_time":(base+timedelta(minutes=n)).isoformat(),"unit":"percent"},
                     {"instrument_id":str(right),"product_id":f"P{n}","value":94.2+n,
                      "device_time":(base+timedelta(minutes=n+1)).isoformat(),"unit":"percent"}])
    monkeypatch.setattr(dashboard,"_ch",lambda *args,**kwargs:rows)
    caller=Principal(None,"test",frozenset({"viewer"}),frozenset())
    result=dashboard.agreement(left,right,"optical_transmission",caller=caller,db=object())
    assert result["status"]=="available" and result["result"]["n"]==3
    assert result["result"]["mean_difference"]==pytest.approx(-0.2)
