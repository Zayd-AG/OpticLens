"""Exact, factory- and vendor-scoped identity decisions at the offline edge.

No spelling heuristics are allowed. A conflicting registration blocks resolution
until a named human selects the physical instrument explicitly.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _checked(factory: str, vendor: str, alias: str, instrument: str | None = None):
    if not all(isinstance(x, str) and x.strip() and len(x) <= 200 for x in (factory, vendor, alias)):
        raise ValueError("factory, source vendor and exact identifier are required")
    if instrument is not None:
        try:
            return str(uuid.UUID(instrument))
        except ValueError as exc:
            raise ValueError("canonical instrument_id must be a UUID") from exc


class IdentityRegistry:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def _decision(self, factory: str, vendor: str, alias: str,
                  instrument: str | None, action: str, actor: str):
        self.connection.execute("""INSERT INTO station_alias_decisions
          (id,factory_code,source_vendor,source_identifier,instrument_id,action,actor,at)
          VALUES (?,?,?,?,?,?,?,?)""",
          (str(uuid.uuid4()),factory,vendor,alias,instrument,action,actor,_now()))

    def register_instrument(self, factory: str, instrument: str, *, actor: str) -> str:
        instrument = _checked(factory,"canonical_registry",instrument,instrument)
        if not actor or not actor.strip():
            raise ValueError("named decision actor required")
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            prior = self.connection.execute("SELECT factory_code FROM station_instruments WHERE instrument_id=?",
                                            (instrument,)).fetchone()
            if prior and prior[0] != factory:
                raise ValueError("canonical instrument already belongs to another factory")
            action = "instrument_duplicate" if prior else "instrument_registered"
            if not prior:
                self.connection.execute("INSERT INTO station_instruments VALUES (?,?,?)",
                                        (instrument,factory,_now()))
            self._decision(factory,"canonical_registry",instrument,instrument,action,actor)
            self.connection.execute("COMMIT")
            return action
        except Exception:
            self.connection.execute("ROLLBACK")
            raise

    def register(self, factory: str, vendor: str, alias: str,
                 instrument: str, *, actor: str) -> str:
        instrument = _checked(factory, vendor, alias, instrument)
        if not actor or not actor.strip():
            raise ValueError("named decision actor required")
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            known = self.connection.execute("""SELECT 1 FROM station_instruments
              WHERE factory_code=? AND instrument_id=?""",(factory,instrument)).fetchone()
            if not known:
                raise ValueError("canonical instrument must be registered in this factory first")
            rows = self.connection.execute("""SELECT instrument_id,state FROM station_aliases
              WHERE factory_code=? AND source_vendor=? AND source_identifier=?""",
              (factory,vendor,alias)).fetchall()
            ids = {row[0] for row in rows}
            if instrument in ids:
                action = "duplicate_registration"
            elif ids:
                self.connection.execute("""UPDATE station_aliases SET state='conflicted'
                  WHERE factory_code=? AND source_vendor=? AND source_identifier=?""",
                  (factory,vendor,alias))
                self.connection.execute("""INSERT INTO station_aliases VALUES (?,?,?,?,?,?)""",
                  (factory,vendor,alias,instrument,"conflicted",_now()))
                action = "conflicting_registration"
            else:
                self.connection.execute("""INSERT INTO station_aliases VALUES (?,?,?,?,?,?)""",
                  (factory,vendor,alias,instrument,"active",_now()))
                action = "registered"
            self._decision(factory,vendor,alias,instrument,action,actor)
            self.connection.execute("COMMIT")
            return action
        except Exception:
            self.connection.execute("ROLLBACK")
            raise

    def resolve_conflict(self, factory: str, vendor: str, alias: str,
                         instrument: str, *, actor: str) -> None:
        instrument = _checked(factory,vendor,alias,instrument)
        if not actor or not actor.strip():
            raise ValueError("named decision actor required")
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            rows = self.connection.execute("""SELECT instrument_id FROM station_aliases
              WHERE factory_code=? AND source_vendor=? AND source_identifier=?""",
              (factory,vendor,alias)).fetchall()
            if len(rows) < 2 or instrument not in {x[0] for x in rows}:
                raise ValueError("explicit resolution requires a registered conflict candidate")
            self.connection.execute("""UPDATE station_aliases SET state=CASE
              WHEN instrument_id=? THEN 'active' ELSE 'rejected' END
              WHERE factory_code=? AND source_vendor=? AND source_identifier=?""",
              (instrument,factory,vendor,alias))
            self._decision(factory,vendor,alias,instrument,"conflict_resolved",actor)
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise

    def resolve(self, factory: str, vendor: str, alias: str) -> str:
        _checked(factory,vendor,alias)
        rows = self.connection.execute("""SELECT instrument_id,state FROM station_aliases
          WHERE factory_code=? AND source_vendor=? AND source_identifier=?""",
          (factory,vendor,alias)).fetchall()
        if not rows:
            raise ValueError("unknown_station_alias")
        if any(state == "conflicted" for _, state in rows):
            raise ValueError("ambiguous_station_alias")
        active = [instrument for instrument,state in rows if state == "active"]
        if len(active) != 1:
            raise ValueError("ambiguous_station_alias")
        return active[0]
