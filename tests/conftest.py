"""Throwaway databases for opt-in integration tests.

Each fixture starts its own container with a random name, port and password, and
removes only that container. The demo stack is never contacted.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]


def docker(*args: str, env: dict | None = None, timeout: int = 180) -> str:
    result = subprocess.run(["docker", *args], cwd=ROOT, env={**os.environ, **(env or {})},
                            text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise AssertionError(f"docker {args[0]} failed: {result.stderr[-2000:]}")
    return result.stdout.strip()


def wait_for(check, seconds: int = 90) -> None:
    deadline = time.monotonic() + seconds
    while True:
        try:
            check()
            return
        except (OSError, AssertionError):
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


class ClickHouse:
    user = "isolated"

    def __init__(self, url: str, password: str):
        self.url, self.password = url, password

    def query(self, sql: str) -> str:
        request = Request(self.url, data=sql.encode(), headers={
            "X-ClickHouse-User": self.user, "X-ClickHouse-Key": self.password})
        with urlopen(request, timeout=30) as response:
            return response.read().decode().strip()

    def count(self, view: str, measurement_id: str) -> int:
        return int(self.query(f"SELECT count() FROM optitrace.{view} "
                              f"WHERE measurement_id = toUUID('{measurement_id}')"))


@pytest.fixture(scope="module")
def isolated_clickhouse():
    name, password = "optitrace_test_ch_" + secrets.token_hex(6), secrets.token_hex(16)
    docker("run", "-d", "--name", name, "-p", "127.0.0.1::8123",
           "-e", "CLICKHOUSE_DB=optitrace", "-e", "CLICKHOUSE_USER=" + ClickHouse.user,
           "-e", "CLICKHOUSE_PASSWORD",
           "-v", f"{ROOT / 'infra' / 'clickhouse' / 'migrations'}:/migrations:ro",
           "clickhouse/clickhouse-server:25.8.11.66",
           env={"CLICKHOUSE_PASSWORD": password}, timeout=600)
    try:
        port = docker("port", name, "8123/tcp").splitlines()[0].rsplit(":", 1)[1]
        warehouse = ClickHouse(f"http://127.0.0.1:{port}", password)
        wait_for(lambda: warehouse.query("SELECT 1"))
        for path in sorted((ROOT / "infra" / "clickhouse" / "migrations").glob("*.sql")):
            docker("exec", name, "sh", "-c", 'clickhouse-client --user "$CLICKHOUSE_USER" '
                   f'--password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/{path.name}')
        yield warehouse
    finally:
        docker("rm", "-f", "-v", name)


@pytest.fixture(scope="module")
def isolated_postgres():
    """Yield a DSN with every ordered migration applied twice."""
    name, password = "optitrace_test_pg_" + secrets.token_hex(6), secrets.token_hex(16)
    docker("run", "-d", "--name", name, "-p", "127.0.0.1::5432",
           "-e", "POSTGRES_USER=isolated", "-e", "POSTGRES_DB=isolated", "-e", "POSTGRES_PASSWORD",
           "-v", f"{ROOT / 'infra' / 'postgres' / 'migrations'}:/migrations:ro", "postgres:17.6",
           env={"POSTGRES_PASSWORD": password}, timeout=600)
    try:
        port = docker("port", name, "5432/tcp").splitlines()[0].rsplit(":", 1)[1]
        # TCP is closed while the image runs its one-off initialization server.
        wait_for(lambda: docker("exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "isolated"))
        for path in sorted((ROOT / "infra" / "postgres" / "migrations").glob("*.sql")) * 2:
            docker("exec", name, "psql", "-q", "-v", "ON_ERROR_STOP=1", "-U", "isolated",
                   "-d", "isolated", "-f", "/migrations/" + path.name)
        yield f"postgresql://isolated:{password}@127.0.0.1:{port}/isolated"
    finally:
        docker("rm", "-f", "-v", name)
