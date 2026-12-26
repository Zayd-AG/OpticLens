"""Scanner scope failures are explicit; they cannot imply complete coverage."""
import uuid

import pytest

import services.api.app
from services.api import anomaly_scan


def test_skips_sparse_and_over_limit_cohorts(monkeypatch):
    candidates=[{"factory_id":"F01","instrument_id":str(uuid.uuid4()),"metric_code":"optical_transmission"}
                for _ in range(2)]
    calls=[0]
    def warehouse(*args,**kwargs):
        calls[0]+=1
        return candidates if calls[0]==1 else ([{}]*47 if calls[0]==2 else [{}]*1001)
    monkeypatch.setattr(anomaly_scan,"_ch",warehouse)
    result=anomaly_scan.scan(object())
    assert result=={"status":"completed_with_skips","candidate_cohorts":2,"created":0,"skipped":2}


def test_candidate_cap_aborts_instead_of_silent_partial_scan(monkeypatch):
    candidate={"factory_id":"F01","instrument_id":str(uuid.uuid4()),"metric_code":"optical_transmission"}
    monkeypatch.setattr(anomaly_scan,"_ch",lambda *args,**kwargs:[candidate]*501)
    with pytest.raises(anomaly_scan.ScanAborted,match="scan incomplete"):
        anomaly_scan.scan(object())


def _outcomes(monkeypatch, behaviour):
    recorded=[]
    monkeypatch.setattr(anomaly_scan,"_record",
        lambda db,outcome,detail=None,**counts:recorded.append((outcome,detail)))
    monkeypatch.setattr(anomaly_scan,"_ch",behaviour)
    return recorded


def test_aborted_scan_is_distinct_from_completed_scan_without_anomalies(monkeypatch):
    recorded=_outcomes(monkeypatch,lambda *args,**kwargs:[])
    assert anomaly_scan.scan_and_record(object())["status"]=="completed"
    candidate={"factory_id":"F01","instrument_id":str(uuid.uuid4()),"metric_code":"optical_transmission"}
    monkeypatch.setattr(anomaly_scan,"_ch",lambda *args,**kwargs:[candidate]*501)
    assert anomaly_scan.scan_and_record(object())=={
        "status":"aborted","detail":"cohort_cap_exceeded","created":0}
    assert recorded==[("completed",None),("aborted","cohort_cap_exceeded")]


def test_failed_scan_is_recorded_and_still_raised(monkeypatch):
    def outage(*args,**kwargs):
        raise TimeoutError
    recorded=_outcomes(monkeypatch,outage)
    with pytest.raises(TimeoutError):
        anomaly_scan.scan_and_record(object())
    assert recorded==[("failed","TimeoutError")]
