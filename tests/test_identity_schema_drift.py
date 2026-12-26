import json
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from services.edge.collector import EdgeStore, ingest_file
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator
from tests.test_edge import aster_record


AT = datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
VALIDATOR = raw_validator(Path('contracts'))


def checked(event, offset=1):
    return normalize(canonical_json(event), str(event.get('instrument_id') or '').encode(),
                     'measurements.raw.v1', 0, offset, AT, VALIDATOR,
                     [('contract_version', str(event.get('schema_version')).encode())])[0]


def test_exact_aliases_conflicts_factories_and_audit():
    with tempfile.TemporaryDirectory() as temp:
        store = EdgeStore(Path(temp) / 'edge.db')
        one, two = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
        store.identity.register_instrument('F01',one,actor='engineer')
        store.identity.register_instrument('F01',two,actor='engineer')
        store.identity.register_instrument('F02',str(uuid.UUID(int=3)),actor='engineer')
        try:
            store.identity.register_instrument('F02',one,actor='engineer')
            assert False, 'one physical UUID cannot be assigned to two factories'
        except ValueError:
            pass
        for alias in ('STATION_001','Station-1','station_01'):
            assert store.identity.register('F01',VENDOR_A,alias,one,actor='engineer') == 'registered'
            assert store.identity.resolve('F01',VENDOR_A,alias) == one
        assert store.identity.register('F01',VENDOR_A,'STATION_001',one,actor='engineer') == 'duplicate_registration'
        other=str(uuid.UUID(int=3))
        assert store.identity.register('F02',VENDOR_A,'STATION_001',other,actor='engineer') == 'registered'
        assert store.identity.resolve('F02',VENDOR_A,'STATION_001') == other
        assert store.identity.register('F01',VENDOR_A,'STATION_001',two,actor='engineer') == 'conflicting_registration'
        try:
            store.identity.resolve('F01',VENDOR_A,'STATION_001')
            assert False, 'conflict must not resolve automatically'
        except ValueError as exc:
            assert 'ambiguous' in str(exc)
        store.identity.resolve_conflict('F01',VENDOR_A,'STATION_001',one,actor='lead')
        assert store.identity.resolve('F01',VENDOR_A,'STATION_001') == one
        assert store.connection.execute('SELECT count(*) FROM station_alias_decisions').fetchone()[0] == 10
        store.close()


def test_alias_event_preserves_original_and_unknown_is_quarantined():
    with tempfile.TemporaryDirectory() as temp:
        store = EdgeStore(Path(temp) / 'edge.db')
        station = 'STATION_001'
        source = aster_record()
        source['instrument_id'] = station
        store.identity.register_instrument('F01',str(uuid.UUID(int=1)),actor='engineer')
        store.identity.register('F01',VENDOR_A,station,str(uuid.UUID(int=1)),actor='engineer')
        event, _ = adapt(VENDOR_A,source,'2026-01-01T00:00:01Z',store.identity.resolve)
        assert event['schema_version'] == 2 and event['source_station_id'] == station
        assert event['source_record']['instrument_id'] == station
        assert checked(event)['validation_status'] == 'valid'
        unknown = dict(source, instrument_id='station_99', sample_seq='8')
        path = Path(temp) / 'bad.jsonl'
        # Direct ingest quarantines through the file adapter's source format.
        import csv
        csvpath = Path(temp) / 'bad.csv'
        with csvpath.open('w',newline='') as file:
            writer=csv.DictWriter(file,fieldnames=unknown.keys());writer.writeheader();writer.writerow(unknown)
        assert ingest_file(store,csvpath,VENDOR_A)['quarantined'] == 1
        assert b'station_99' in store.connection.execute('SELECT source_payload FROM local_quarantine').fetchone()[0]
        store.close()


def test_alias_reassignment_cannot_duplicate_a_physical_source_row():
    import csv
    with tempfile.TemporaryDirectory() as temp:
        store=EdgeStore(Path(temp)/'edge.db')
        one,two=str(uuid.UUID(int=1)),str(uuid.UUID(int=2))
        for instrument in (one,two):
            store.identity.register_instrument('F01',instrument,actor='engineer')
        store.identity.register('F01',VENDOR_A,'STATION_001',one,actor='engineer')
        source=dict(aster_record(),instrument_id='STATION_001')
        path=Path(temp)/'station.csv'
        with path.open('w',newline='') as file:
            writer=csv.DictWriter(file,fieldnames=source.keys())
            writer.writeheader()
            writer.writerow(source)
        assert ingest_file(store,path,VENDOR_A)['accepted']==1
        store.identity.register('F01',VENDOR_A,'STATION_001',two,actor='engineer')
        store.identity.resolve_conflict('F01',VENDOR_A,'STATION_001',two,actor='lead')
        assert ingest_file(store,path,VENDOR_A)['quarantined']==1
        assert store.connection.execute('SELECT count(*) FROM outbox').fetchone()[0]==1
        assert 'source_reassigned_instrument' in store.connection.execute(
            'SELECT reason FROM local_quarantine').fetchone()[0]
        store.close()


def test_optional_metadata_survives_and_breaking_schema_drifts_quarantine():
    source = aster_record()
    source.pop('operator_id');source.pop('lot_id');source.pop('ambient_temp_c')
    event, _ = adapt(VENDOR_A,source,'2026-01-01T00:00:01Z')
    assert event['schema_version'] == 2
    row = checked(event)
    assert row['validation_status'] == 'valid'
    assert row['operator_id'] is None and row['lot_id'] is None and row['ambient_temp_c'] is None
    original, _ = adapt(VENDOR_A,aster_record(),'2026-01-01T00:00:01Z')
    assert checked(original)['validation_status'] == 'valid'
    injected={k:v for k,v in original.items() if k not in ('source_vendor','source_record','source_hash')}
    injected.update(schema_version=2,source_station_id='UNKNOWN-ALIAS')
    assert 'unverified_station_alias' in checked(injected)['validation_reasons']
    extended_source=dict(aster_record(),firmware_revision='2.7')
    extended,_=adapt(VENDOR_A,extended_source,'2026-01-01T00:00:01Z')
    assert extended['schema_version']==2
    assert checked(extended)['validation_status']=='valid'
    # Aster's documented sequence field accepts decimal digits and is emitted
    # as an integer; an unadapted raw-event type change remains breaking.
    assert isinstance(extended['sample_seq'],int)
    changes = [
        ({**original,'schema_version':99},'unsupported_schema_version'),
        ({k:v for k,v in original.items() if k != 'unit'},'missing_measurement_unit'),
        ({**original,'sample_seq':'7'},'numeric_type_changed'),
        ({**original,'unit':'degree'},'noncanonical_unit'),
        ({**original,'instrument_id':None},'unexpected_null'),
        ({**original,'station':'STATION_001'},'renamed_field'),
    ]
    for i,(changed,reason) in enumerate(changes,10):
        row = checked(changed,i)
        assert row['validation_status'] == 'invalid',reason
        assert reason in row['validation_reasons'],(reason,row['validation_reasons'])
        assert row['raw_payload']


def test_reference_without_calibration_identifier_is_quarantined():
    from services.edge.vendors import VENDOR_REFERENCE
    source={"factory_id":"F01","instrument_id":str(uuid.UUID(int=1)),
      "boot_id":str(uuid.UUID(int=4)),"sample_seq":1,"cycle_id":str(uuid.UUID(int=5)),
      "device_time":"2026-01-01T00:00:00Z","reference_id":str(uuid.UUID(int=8)),
      "operator_id":None,"metric_code":"optical_transmission","reading":"94.0",
      "unit":"percent","ambient_temp_c":None}
    event,_=adapt(VENDOR_REFERENCE,source,'2026-01-01T00:00:01Z')
    assert checked(event)['validation_status']=='valid'
    event['reference_id']=None
    row=checked(event)
    assert row['validation_status']=='invalid'
    assert 'missing_calibration_reference' in row['validation_reasons']
