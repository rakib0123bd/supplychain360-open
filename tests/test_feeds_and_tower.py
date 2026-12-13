"""Feed tolerance, persistence, workflow and the hash-chained event history."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from conftest import AS_OF, container, feeds, material, port, recon, shipment
from sqlalchemy import text

from supplychain360.feeds import load_feed
from supplychain360.tower import ControlTower, analyze, exception_id, make_engine

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def tower():
    return ControlTower(make_engine("sqlite://"))


# ---------------------------------------------------------------- feed loading
def test_valid_feed_is_accepted():
    result = load_feed("port_risk", feeds([], ports=[port()])["port_risk"])
    assert result.available and len(result.records) == 1 and result.rejected == []
    assert result.data_label == "synthetic"


@pytest.mark.parametrize("payload, fragment", [
    (None, "not provided"),
    (["a list"], "top level must be an object"),
    ({"schema": "something.else/v1", "ports": []}, "schema mismatch"),
    ({"schema": "portwatch.port_risk/v1", "ports": {"x": 1}}, "must be a list"),
])
def test_unusable_feed_is_unavailable_with_reason(payload, fragment):
    result = load_feed("port_risk", payload)
    assert not result.available and fragment in result.error


def test_bad_records_are_quarantined_and_good_ones_kept():
    bad_enum = port(code="USSAV", level="severe")
    bad_score = port(code="USHOU", score=1.7)
    missing = {"port_code": "USOAK"}
    payload = feeds([], ports=[port(), bad_enum, bad_score, missing, "garbage", port()])["port_risk"]
    result = load_feed("port_risk", payload)
    assert [r["port_code"] for r in result.records] == ["USLAX"]
    assert len(result.rejected) == 4
    assert result.duplicates == 1  # the repeated USLAX / 2026-12 row
    assert {r["index"] for r in result.rejected} == {1, 2, 3, 4}


def test_impossible_calendar_date_is_rejected():
    result = load_feed("shipments", feeds([shipment(planned_eta="2026-02-30")])["shipments"])
    assert result.records == [] and "planned_eta" in result.rejected[0]["reason"]


def test_pipeline_degrades_gracefully_when_signal_feeds_are_missing():
    payloads = {"shipments": feeds([shipment(current_eta="2026-12-27")])["shipments"], "port_risk": {"schema": "wrong"}}
    snap = analyze(payloads, AS_OF)
    assert snap.ok
    assert [f.type for f in snap.findings["SHP-000001"]] == ["FREIGHT_DELAY"]
    status = {s["feed"]: s["available"] for s in snap.feed_status}
    assert status == {"shipments": True, "port_risk": False, "container_risk": False,
                      "reconciliation": False, "material_risk": False}


def test_pipeline_reports_failure_without_shipments_feed():
    snap = analyze({"port_risk": feeds([], ports=[port()])["port_risk"]}, AS_OF)
    assert not snap.ok and "shipments feed unavailable" in snap.error


# ------------------------------------------------------------ persistence
def full_payload(delay_to="2026-12-23"):
    return feeds(
        [shipment(current_eta=delay_to), shipment("SHP-000002", po_number="PO-10002", container_id="DEMU7654321", stage="at_port")],
        ports=[port(level="high")],
        containers=[container("SHP-000002", days=-1, level="critical", cid="DEMU7654321", accrued=175.0, projected=700.0)],
        recon=[recon()],
        materials=[material()],
    )


def test_ingest_persists_exceptions_with_recommendations_and_events(tower):
    snap = tower.ingest(full_payload(), AS_OF, now=NOW)
    assert snap.ok and snap.opened == len(tower.list_exceptions(status="open")) > 0
    by_type = {e["type"] for e in tower.list_exceptions(shipment_id="SHP-000001")}
    assert by_type == {"FREIGHT_DELAY", "PORT_CONGESTION", "DATA_MISMATCH", "INVENTORY_RISK", "PRODUCTION_DISRUPTION"}
    assert all(e["recommendations"] for e in tower.list_exceptions())
    events = tower.events(shipment_id="SHP-000001")
    assert {e["event_type"] for e in events} == {"EXCEPTION_OPENED"}
    assert tower.get_shipment("SHP-000001")["status"] == "delayed"
    assert tower.latest_snapshot()["kpis"]["potential_dnd_exposure_usd"] == 700.0


def test_reingest_is_idempotent_and_tracks_changes(tower):
    tower.ingest(full_payload(), AS_OF, now=NOW)
    before = tower.list_exceptions()
    events_before = len(tower.events())

    again = tower.ingest(full_payload(), AS_OF, now=NOW)
    assert (again.opened, again.changed, again.cleared) == (0, 0, 0)
    assert tower.list_exceptions() == before
    assert len(tower.events()) == events_before + 1  # only the FEEDS_INGESTED record

    worse = tower.ingest(full_payload(delay_to="2027-01-02"), AS_OF, now=NOW)  # 13-day slip: medium -> critical
    assert worse.changed == 1
    xid = exception_id("SHP-000001", "FREIGHT_DELAY")
    assert tower.get_exception(xid)["severity"] == "critical"

    fixed = tower.ingest(full_payload(delay_to="2026-12-20"), AS_OF, now=NOW)  # back on plan
    assert tower.get_exception(xid)["status"] == "cleared"
    assert fixed.cleared == 1  # only the delay: port congestion still sustains the compound disruption
    assert tower.get_exception(exception_id("SHP-000001", "PRODUCTION_DISRUPTION"))["status"] == "open"
    assert len(tower.kpi_history()) == 4


def test_cleared_count_explained(tower):
    """When both triggers disappear (delay fixed, port feed empty) the compound exception clears too."""
    tower.ingest(full_payload(), AS_OF, now=NOW)
    payload = full_payload(delay_to="2026-12-20")
    payload["port_risk"]["ports"] = []
    result = tower.ingest(payload, AS_OF, now=NOW)
    cleared = {e["type"] for e in tower.list_exceptions(status="cleared")}
    assert cleared == {"FREIGHT_DELAY", "PORT_CONGESTION", "PRODUCTION_DISRUPTION"}
    assert result.cleared == 4  # three on SHP-000001 plus the port congestion on SHP-000002


def test_acknowledge_resolve_workflow_and_invalid_transitions(tower):
    tower.ingest(full_payload(), AS_OF, now=NOW)
    xid = exception_id("SHP-000002", "DND_EXPOSURE")
    assert tower.acknowledge(xid, "j.doe", "drayage booked", now=NOW)["status"] == "acknowledged"
    with pytest.raises(ValueError):
        tower.acknowledge(xid, "j.doe", now=NOW)
    assert tower.resolve(xid, "j.doe", "container returned", now=NOW)["status"] == "resolved"
    with pytest.raises(ValueError):
        tower.resolve(xid, "j.doe", now=NOW)
    with pytest.raises(KeyError):
        tower.acknowledge("X-NOPE", "j.doe", now=NOW)
    mine = [e for e in tower.events(shipment_id="SHP-000002") if e["payload"]["exception_id"] == xid]
    assert [e["event_type"] for e in mine] == ["EXCEPTION_OPENED", "EXCEPTION_ACKNOWLEDGED", "EXCEPTION_RESOLVED"]
    assert mine[1]["payload"]["note"] == "drayage booked" and mine[1]["actor"] == "j.doe"

    tower.ingest(full_payload(), AS_OF, now=NOW)  # still detected -> reopened, with history kept
    assert tower.get_exception(xid)["status"] == "open"
    assert tower.events(shipment_id="SHP-000002")[-1]["event_type"] == "EXCEPTION_REOPENED"


def test_failed_ingest_is_recorded_but_changes_nothing(tower):
    tower.ingest(full_payload(), AS_OF, now=NOW)
    before = tower.list_exceptions()
    snap = tower.ingest({"shipments": "broken"}, AS_OF, now=NOW)
    assert not snap.ok
    assert tower.list_exceptions() == before
    assert tower.events()[-1]["payload"]["ok"] is False


def test_event_chain_verifies_and_detects_tampering(tower):
    tower.ingest(full_payload(), AS_OF, now=NOW)
    tower.acknowledge(exception_id("SHP-000002", "DND_EXPOSURE"), "j.doe", now=NOW)
    check = tower.verify_chain()
    assert check["ok"] and check["events"] == len(tower.events())

    with tower.engine.begin() as conn:  # someone edits history directly in the database
        conn.execute(text("UPDATE sc360_events SET actor = 'somebody-else' WHERE seq = 3"))
    tampered = tower.verify_chain()
    assert tampered == {"ok": False, "events": 2, "first_bad_seq": 3}


def test_event_chain_detects_deleted_row(tower):
    tower.ingest(full_payload(), AS_OF, now=NOW)
    with tower.engine.begin() as conn:
        conn.execute(text("DELETE FROM sc360_events WHERE seq = 2"))
    assert tower.verify_chain()["ok"] is False


def test_sqlite_file_database_round_trip(tmp_path):
    url = f"sqlite:///{(tmp_path / 'tower.db').as_posix()}"
    ControlTower(make_engine(url)).ingest(full_payload(), AS_OF, now=NOW)
    reopened = ControlTower(make_engine(url))
    assert len(reopened.list_shipments()) == 2
    assert reopened.verify_chain()["ok"]
