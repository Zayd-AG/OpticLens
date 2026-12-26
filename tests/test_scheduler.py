import uuid
from datetime import datetime, timedelta, timezone

from services.api.scheduler import collect_alerts


def test_scheduler_classifies_expiry_missing_verification_overdue_and_assignment():
    at = datetime(2026, 3, 8, 6, 30, tzinfo=timezone.utc)
    instrument = uuid.uuid4()
    certificate = uuid.uuid4()
    calibration = uuid.uuid4()
    row = {"id": instrument, "timezone": "America/New_York", "calibration_id": calibration,
           "reference_id": certificate, "performed_at": at - timedelta(days=10),
           "result": "pass", "signed_off_at": at - timedelta(days=10),
           "certificate_id": certificate, "valid_from": at - timedelta(days=20),
           "valid_to": at + timedelta(days=5)}
    task = {"id": uuid.uuid4(), "instrument_id": instrument, "timezone": "America/New_York",
            "status": "approved", "due_at": at - timedelta(hours=1),
            "assignee_id": None, "scheduled_start_at": None}
    alerts = collect_alerts([row],[task],{},at)
    assert {x["kind"] for x in alerts} == {"upcoming_expiration","missing_verification",
                                            "overdue_maintenance","pending_assignment"}
    assert all(x["local_date"] == at.astimezone(__import__('zoneinfo').ZoneInfo('America/New_York')).date()
               for x in alerts)
    assert "missing_verification" not in {x["kind"] for x in collect_alerts([row],[],None,at)}
    qualified={(str(instrument),str(certificate)):at-timedelta(days=1)}
    assert "missing_verification" not in {x["kind"] for x in collect_alerts([row],[],qualified,at)}
    wrong_certificate={(str(instrument),str(uuid.uuid4())):at-timedelta(days=1)}
    assert "missing_verification" in {x["kind"] for x in collect_alerts([row],[],wrong_certificate,at)}
    expired = dict(row,valid_to=at-timedelta(seconds=1))
    assert "expired_certification" in {x["kind"] for x in collect_alerts([expired],[],{},at)}
