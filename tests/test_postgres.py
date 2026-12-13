"""Runs only when SC360_TEST_DATABASE_URL points at a disposable PostgreSQL database (see CI workflow)."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from conftest import AS_OF, feeds, shipment

from supplychain360.tower import ControlTower, exception_id, make_engine, metadata

URL = os.environ.get("SC360_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SC360_TEST_DATABASE_URL not set")


def test_ingest_workflow_and_chain_on_external_database():
    engine = make_engine(URL)
    metadata.drop_all(engine)
    tower = ControlTower(engine)
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    snap = tower.ingest(feeds([shipment(current_eta="2026-12-28")]), AS_OF, now=now)
    assert snap.ok and snap.opened == 1
    xid = exception_id("SHP-000001", "FREIGHT_DELAY")
    assert tower.acknowledge(xid, "ci", now=now)["status"] == "acknowledged"
    assert tower.ingest(feeds([shipment(current_eta="2026-12-28")]), AS_OF, now=now).opened == 0
    assert tower.verify_chain() == {"ok": True, "events": 4, "first_bad_seq": None}
    metadata.drop_all(engine)
