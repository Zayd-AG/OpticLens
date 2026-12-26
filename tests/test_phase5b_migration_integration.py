"""Opt-in one-sided specification DDL and recurring-alert migration checks."""
import os
import uuid
from datetime import datetime, timezone

import pytest

from scripts.seed_dashboard import env
from services.api.repository import Repository


@pytest.mark.skipif(os.getenv('OPTITRACE_PHASE5B_INTEGRATION')!='1',
                    reason='requires migrated local PostgreSQL')
def test_one_sided_specification_and_new_tables():
    env()
    db=Repository()
    recipe='phase5b-one-sided-'+uuid.uuid4().hex[:8]
    with db._connect() as conn:
        row=conn.execute("""INSERT INTO product_specifications
          (id,recipe_id,metric_code,lower_limit,upper_limit,effective_from,revision)
          VALUES (%s,%s,'optical_transmission',NULL,95,%s,'one-sided-test')
          RETURNING lower_limit,upper_limit""",
          (uuid.uuid4(),recipe,datetime(2020,1,1,tzinfo=timezone.utc))).fetchone()
        assert row['lower_limit'] is None and float(row['upper_limit'])==95
        assert conn.execute("SELECT count(*) n FROM information_schema.tables WHERE table_name IN ('instrument_reference_tolerances','calibration_scheduler_runs','calibration_alerts')").fetchone()['n']==3
        conn.rollback()
