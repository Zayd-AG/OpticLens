import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from services.simulator.simulator import SimulatorConfig, generate
from services.edge.vendors import canonical_json
from services.stream.normalize import normalize, raw_validator


def test_seeded_optional_and_required_metadata_defects():
    raw=json.loads(Path('configs/demo.json').read_text())
    raw['metadata_defects']={"missing_operator":1,"missing_batch":1,
        "missing_environment":1,"missing_unit":0.1,"missing_instrument":0.1,
        "unknown_station_alias":0.1,"missing_calibration_reference":0.1}
    raw['reference_every_days']=2
    config=SimulatorConfig.from_dict(raw)
    with tempfile.TemporaryDirectory() as directory:
        op=Path(directory)/'operational';truth=Path(directory)/'truth'
        manifest=generate(config,op,truth)
        events=[json.loads(x) for x in (op/'measurements.ndjson').read_text().splitlines()]
        assert manifest['metadata_defects']['missing_operator']==len(events)+manifest['reference_measurements']
        assert all(x.get('operator_id') is None and x.get('ambient_temp_c') is None for x in events)
        valid=invalid=0
        validator=raw_validator(Path('contracts'))
        for i,event in enumerate(events[:100]):
            timestamp=datetime.fromisoformat(event['device_time'].replace('Z','+00:00'))+timedelta(seconds=2)
            row,_,_=normalize(canonical_json(event),str(event.get('instrument_id') or '').encode(),
                              'measurements.raw.v1',0,i,timestamp,validator,
                              [('contract_version',b'2')])
            valid += row['validation_status']=='valid'
            invalid += row['validation_status']=='invalid'
            if row['validation_status']=='valid':
                assert row['operator_id'] is None and row['lot_id'] is None
        assert valid and invalid
        assert (truth/'event_labels.ndjson').exists()
        assert not (op/'event_labels.ndjson').exists()
