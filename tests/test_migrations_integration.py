"""Real Compose-backed migration checks; opt in with OPTITRACE_INTEGRATION=1."""

import os
import secrets
import shutil
import subprocess
import unittest
from pathlib import Path

try:
    import pytest
    pytestmark = pytest.mark.integration
except ImportError:
    pass


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.getenv("OPTITRACE_INTEGRATION") == "1", "set OPTITRACE_INTEGRATION=1 to run Docker integration checks")
class MigrationIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("docker"):
            raise unittest.SkipTest("Docker CLI is unavailable")
        cls.environment = os.environ.copy()
        cls.environment.update({
            "COMPOSE_PROJECT_NAME": f"optitrace_it_{os.getpid()}",
            "POSTGRES_USER": "optitrace_it",
            "POSTGRES_DB": "optitrace_it",
            "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
            "CLICKHOUSE_USER": "optitrace_it",
            "CLICKHOUSE_PASSWORD": secrets.token_urlsafe(24),
            "KAFKA_CLUSTER_ID": secrets.token_urlsafe(16)[:22],
        })
        try:
            cls._run("up", "-d", "--wait", timeout=240)
            cls._migrate()
        except Exception:
            cls._run("down", "-v", timeout=120, check=False)
            raise

    @classmethod
    def tearDownClass(cls):
        cls._run("down", "-v", timeout=120)

    @classmethod
    def _run(cls, *args, timeout=60, check=True, input_text=None):
        return subprocess.run(["docker", "compose", *args], cwd=ROOT, env=cls.environment,
                              text=True, capture_output=True, timeout=timeout, check=check, input=input_text)

    @classmethod
    def _migrate(cls):
        cls._run("exec", "-T", "postgres", "sh", "-c",
                 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/001_core.sql')
        cls._run("exec", "-T", "clickhouse", "sh", "-c",
                 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/001_measurements.sql')

    def test_migrations_are_rerunnable_and_constraints_exist(self):
        for _ in range(2):
            self._migrate()
        tables = self._run("exec", "-T", "postgres", "sh", "-c",
                           'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) FROM information_schema.tables WHERE table_schema = \'public\' AND table_name IN (\'factories\',\'instruments\',\'operators\',\'manufacturing_batches\',\'calibration_events\',\'maintenance_tasks\',\'investigations\',\'audit_records\')"')
        self.assertEqual(tables.stdout.strip(), "8")
        ch = self._run("exec", "-T", "clickhouse", "sh", "-c",
                       'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT count() FROM system.tables WHERE database = \'optitrace\' AND name IN (\'measurement_attempts\',\'canonical_measurements_v1\',\'measurement_conflicts_v1\')"')
        self.assertEqual(ch.stdout.strip(), "3")
        invalid_fk = self._run("exec", "-T", "postgres", "sh", "-c",
                               'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "INSERT INTO instruments(id,factory_id,serial,instrument_type,installed_at) VALUES (gen_random_uuid(),gen_random_uuid(),\'bad\',\'test\',now())"',
                               check=False)
        self.assertNotEqual(invalid_fk.returncode, 0)

    def test_canonical_view_deduplicates_and_excludes_conflicts(self):
        import uuid
        measurement_id = str(uuid.uuid4())
        client = 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery'
        insert_prefix = ("INSERT INTO optitrace.measurement_attempts "
                         "(attempt_id, measurement_id, payload_hash, normalized_hash, raw_payload, kafka_topic, kafka_partition, kafka_offset, "
                         "schema_version, validation_version, validation_status, factory_id, metric_code, value_normalized, canonical_unit) VALUES ")
        rows = [
            ("a", "a" * 64, 1),
            ("a-replay", "a" * 64, 1),
            ("conflict", "b" * 64, 2),
        ]
        for attempt, payload_hash, offset in rows[:2]:
            sql = insert_prefix + f"('{attempt}', toUUID('{measurement_id}'), '{payload_hash}', '{'c' * 64}', 'raw', 'measurements.raw.v1', 0, {offset}, 1, 1, 'valid', 'F01', 'resolution', 80.0, 'lp/mm');"
            self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=sql)
        query = f"SELECT count() FROM optitrace.canonical_measurements_v1 WHERE measurement_id = toUUID('{measurement_id}')"
        canonical = self._run("exec", "-T", "clickhouse", "sh", "-c",
                              'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD"',
                              input_text=query)
        self.assertEqual(canonical.stdout.strip(), "1")
        attempt, payload_hash, offset = rows[2]
        sql = insert_prefix + f"('{attempt}', toUUID('{measurement_id}'), '{payload_hash}', '{'d' * 64}', 'changed', 'measurements.raw.v1', 0, {offset}, 1, 1, 'valid', 'F02', 'resolution', 90.0, 'lp/mm');"
        self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=sql)
        canonical = self._run("exec", "-T", "clickhouse", "sh", "-c",
                              'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD"',
                              input_text=query)
        self.assertEqual(canonical.stdout.strip(), "0")
        conflict = self._run("exec", "-T", "clickhouse", "sh", "-c",
                             'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD"',
                             input_text=f"SELECT count() FROM optitrace.measurement_conflicts_v1 WHERE measurement_id = toUUID('{measurement_id}')")
        self.assertEqual(conflict.stdout.strip(), "1")

    def test_multiple_unique_events_and_merges_preserve_global_conflicts(self):
        import uuid
        ids = [str(uuid.uuid4()) for _ in range(4)]
        client = 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD"'
        columns = ("(attempt_id, measurement_id, payload_hash, normalized_hash, raw_payload, kafka_topic, "
                   "kafka_partition, kafka_offset, schema_version, validation_version, validation_status, "
                   "factory_id, metric_code, value_normalized, canonical_unit)")
        rows = [
            ("unique-a", ids[0], "a", "a", "F01", 80.0),
            ("unique-b", ids[1], "b", "b", "F01", 81.0),
            ("unique-c", ids[2], "c", "c", "F01", 82.0),
            ("replay-a", ids[0], "a", "a", "F01", 80.0),
            ("conflict-c", ids[2], "d", "d", "F02", 90.0),
            ("unique-d", ids[3], "e", "e", "F01", 83.0),
            ("normalization-conflict-d", ids[3], "e", "f", "F01", 84.0),
        ]
        for offset, (attempt, measurement_id, raw_hash, normalized_hash, factory, value) in enumerate(rows, start=100):
            sql = (f"INSERT INTO optitrace.measurement_attempts {columns} VALUES "
                   f"('{attempt}', toUUID('{measurement_id}'), '{raw_hash * 64}', '{normalized_hash * 64}', "
                   f"'raw', 'measurements.raw.v1', 0, {offset}, 1, 1, 'valid', '{factory}', "
                   f"'resolution', {value}, 'lp/mm')")
            self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=sql)
        selection = ",".join(f"toUUID('{measurement_id}')" for measurement_id in ids)
        canonical_sql = ("SELECT count() FROM optitrace.canonical_measurements_v1 "
                         f"WHERE measurement_id IN ({selection}) AND factory_id = 'F01'")
        conflict_sql = f"SELECT count() FROM optitrace.measurement_conflicts_v1 WHERE measurement_id IN ({selection})"
        for _ in range(3):
            canonical = self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=canonical_sql)
            conflicts = self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=conflict_sql)
            self.assertEqual(canonical.stdout.strip(), "2")
            self.assertEqual(conflicts.stdout.strip(), "2")
        self._run("exec", "-T", "clickhouse", "sh", "-c", client,
                  input_text="OPTIMIZE TABLE optitrace.measurement_attempts FINAL")
        for _ in range(3):
            canonical = self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=canonical_sql)
            conflicts = self._run("exec", "-T", "clickhouse", "sh", "-c", client, input_text=conflict_sql)
            self.assertEqual(canonical.stdout.strip(), "2")
            self.assertEqual(conflicts.stdout.strip(), "2")

    def test_raw_topic_has_24_partitions(self):
        self._run("exec", "-T", "kafka", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "kafka:9092",
                  "--create", "--if-not-exists", "--topic", "measurements.raw.v1", "--partitions", "24", "--replication-factor", "1")
        result = self._run("exec", "-T", "kafka", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "kafka:9092",
                           "--describe", "--topic", "measurements.raw.v1")
        self.assertIn("PartitionCount: 24", result.stdout)


if __name__ == "__main__":
    unittest.main()
