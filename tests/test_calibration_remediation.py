from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

from services.api.calibration import aggregate_certification
from services.api.scheduler import collect_alerts
from services.agent.tools import ToolGateway
from tests.test_agent import _snapshot


def test_pass_on_other_metric_cannot_clear_failed_calibration():
    at = datetime(2026, 1, 20, tzinfo=timezone.utc)
    instrument = uuid.uuid4()
    transmission, haze = uuid.uuid4(), uuid.uuid4()
    certs = [
        {"id": transmission, "metric_code": "optical_transmission",
         "valid_from": at-timedelta(days=30), "valid_to": at+timedelta(days=30)},
        {"id": haze, "metric_code": "haze",
         "valid_from": at-timedelta(days=30), "valid_to": at+timedelta(days=30)},
    ]
    calibrations = [
        {"id": uuid.uuid4(), "reference_id": transmission,
         "performed_at": at-timedelta(days=10), "signed_off_at": at-timedelta(days=10),
         "result": "fail"},
        {"id": uuid.uuid4(), "reference_id": haze,
         "performed_at": at-timedelta(days=5), "signed_off_at": at-timedelta(days=5),
         "result": "pass"},
    ]
    state = aggregate_certification(calibrations, certs,
        {"optical_transmission", "haze"}, at)
    assert state["status"] == "failed_calibration"
    assert state["metrics"]["optical_transmission"]["status"] == "failed_calibration"
    assert state["metrics"]["haze"]["status"] == "certified"
    row = {"id": instrument, "timezone": "UTC", "metric_code": "optical_transmission",
           "calibration_id": calibrations[0]["id"], "reference_id": transmission,
           "performed_at": calibrations[0]["performed_at"], "result": "fail",
           "signed_off_at": calibrations[0]["signed_off_at"],
           "certificate_id": transmission, "valid_from": certs[0]["valid_from"],
           "valid_to": certs[0]["valid_to"]}
    assert "failed_calibration" in {x["kind"] for x in collect_alerts([row], [], {}, at)}


def test_agent_certification_uses_incident_metric_only():
    source = _snapshot()
    later = dict(source.calibrations[0], id=str(uuid.uuid4()),
                 reference_id=str(uuid.uuid4()), result="pass")
    later_cert = dict(source.certificates[0], id=later["reference_id"], metric_code="haze")
    earlier_failed = dict(source.calibrations[0], result="fail")
    snapshot = replace(source, calibrations=(later, earlier_failed),
                       certificates=(source.certificates[0], later_cert))
    item = ToolGateway(snapshot).call("calibration_certification", {})["evidence"][0]
    assert item["value"]["status"] != "certified"
    assert item["source_ids"][0] == earlier_failed["id"]
