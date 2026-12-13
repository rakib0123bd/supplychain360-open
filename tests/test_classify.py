"""Hand-specified cases for every classification rule."""
from __future__ import annotations

from conftest import AS_OF, container, feeds, material, port, recon, shipment

from supplychain360.classify import Rules, eta_slip_days
from supplychain360.protocols import recommend
from supplychain360.tower import analyze


def findings_for(payloads, sid="SHP-000001", rules=Rules()):
    snap = analyze(payloads, AS_OF, rules)
    assert snap.ok, snap.error
    return {f.type: f for f in snap.findings[sid]}, snap


def test_clean_shipment_has_no_exceptions_and_is_on_schedule():
    found, snap = findings_for(feeds([shipment()]))
    assert found == {}
    assert snap.statuses["SHP-000001"] == "on_schedule"


def test_delay_thresholds_and_severity():
    # planned 2026-12-20; a 1-day slip is inside tolerance, 2 = medium, 5 = high, 10 = critical
    for current, expected in [("2026-12-21", None), ("2026-12-22", "medium"), ("2026-12-25", "high"), ("2026-12-30", "critical")]:
        found, snap = findings_for(feeds([shipment(current_eta=current)]))
        if expected is None:
            assert "FREIGHT_DELAY" not in found
        else:
            assert found["FREIGHT_DELAY"].severity == expected
            assert snap.statuses["SHP-000001"] == "delayed"


def test_configurable_delay_threshold():
    found, _ = findings_for(feeds([shipment(current_eta="2026-12-21")]), rules=Rules(delay_min_days=1))
    assert "FREIGHT_DELAY" in found


def test_in_transit_shipment_with_passed_eta_is_overdue():
    s = shipment(planned_eta="2026-12-05", current_eta="2026-12-05")  # 7 days before as_of, never arrived
    assert eta_slip_days(s, AS_OF) == 7
    found, _ = findings_for(feeds([s]))
    assert found["FREIGHT_DELAY"].severity == "high"


def test_delivered_shipment_raises_no_delay_exception_but_counts_in_on_time_kpi():
    late = shipment("SHP-000001", stage="delivered", planned_delivery="2026-12-01", delivered_date="2026-12-06")
    ok = shipment("SHP-000002", stage="delivered", planned_delivery="2026-12-01", delivered_date="2026-12-02")
    snap = analyze(feeds([late, ok]), AS_OF)
    assert snap.findings["SHP-000001"] == []
    assert snap.kpis["on_time_delivery_pct"] == 50.0  # one of two within the 1-day tolerance
    assert snap.kpis["active_shipments"] == 0


def test_port_congestion_only_for_elevated_levels_and_pre_gate_out_stages():
    assert "PORT_CONGESTION" in findings_for(feeds([shipment()], ports=[port(level="critical")]))[0]
    assert "PORT_CONGESTION" not in findings_for(feeds([shipment()], ports=[port(level="moderate")]))[0]
    assert "PORT_CONGESTION" not in findings_for(feeds([shipment(stage="gate_out")], ports=[port(level="critical")]))[0]
    assert "PORT_CONGESTION" not in findings_for(feeds([shipment(port_code="USSAV")], ports=[port(level="critical")]))[0]


def test_port_risk_uses_latest_period_not_after_as_of():
    ports = [port(level="critical", period="2026-10"), port(level="low", period="2026-12", score=0.1),
             port(level="critical", period="2027-01")]
    assert "PORT_CONGESTION" not in findings_for(feeds([shipment()], ports=ports))[0]


def test_dnd_exposure_levels_and_amounts():
    s = shipment(stage="at_port")
    found, snap = findings_for(feeds([s], containers=[container(days=-2, level="critical", accrued=350.0, projected=875.0)]))
    f = found["DND_EXPOSURE"]
    assert f.severity == "critical"
    assert "expired 2 day(s) ago" in f.detail
    assert f.metrics["projected_charge_usd"] == 875.0
    assert snap.kpis["potential_dnd_exposure_usd"] == 875.0
    # moderate and low clocks are tracked in exposure but do not raise an exception
    found, snap = findings_for(feeds([s], containers=[container(days=3, level="moderate", projected=0.0)]))
    assert "DND_EXPOSURE" not in found


def test_dnd_matches_by_container_id_when_feed_has_no_shipment_id():
    c = container(days=0, level="high")
    c["shipment_id"] = None
    assert "DND_EXPOSURE" in findings_for(feeds([shipment(stage="at_port")], containers=[c]))[0]


def test_container_number_fallback_ignores_records_belonging_to_another_shipment():
    other = container(sid="SHP-000777", days=-3, level="critical")  # same container number, different shipment
    assert "DND_EXPOSURE" not in findings_for(feeds([shipment(stage="at_port")], containers=[other]))[0]


def test_data_mismatch_links_by_shipment_or_po_and_keeps_upstream_severity():
    by_ship = recon(severity="high")
    by_po = recon(xid="EXC-000002", sid=None, severity="low", type_="date_mismatch")
    snap = analyze(feeds([shipment()], recon=[by_ship, by_po]), AS_OF)
    mismatches = [f for f in snap.findings["SHP-000001"] if f.type == "DATA_MISMATCH"]
    assert sorted(f.severity for f in mismatches) == ["high", "low"]
    assert {f.key for f in mismatches} == {"EXC-000001", "EXC-000002"}


def test_inventory_risk_and_compound_production_disruption():
    found, _ = findings_for(feeds([shipment()], materials=[material(level="critical")]))
    assert found["INVENTORY_RISK"].severity == "critical"
    assert "PRODUCTION_DISRUPTION" not in found  # at-risk material but shipment itself is fine

    found, snap = findings_for(feeds([shipment(current_eta="2026-12-23")], materials=[material(level="high")]))
    assert found["PRODUCTION_DISRUPTION"].severity == "critical"
    assert snap.kpis["high_risk_shipments"] == 1

    found, _ = findings_for(feeds([shipment()], ports=[port(level="high")], materials=[material(level="high")]))
    assert "PRODUCTION_DISRUPTION" in found

    found, _ = findings_for(feeds([shipment()], materials=[material(level="moderate")]))
    assert "INVENTORY_RISK" not in found


def test_inventory_risk_can_link_through_po_number():
    m = material(level="high", shipments=(), pos=("PO-10001",))
    assert "INVENTORY_RISK" in findings_for(feeds([shipment()], materials=[m]))[0]


def test_status_and_kpi_counts():
    ships = [
        shipment("SHP-000001"),                                   # on schedule
        shipment("SHP-000002", current_eta="2026-12-27"),         # delayed
        shipment("SHP-000003", stage="at_port"),                  # at risk through D&D
        shipment("SHP-000004", stage="delivered", planned_delivery="2026-12-01", delivered_date="2026-12-01"),
    ]
    snap = analyze(feeds(ships, containers=[container("SHP-000003", days=1, level="high", projected=350.0)]), AS_OF)
    assert snap.kpis["status"] == {"on_schedule": 1, "at_risk": 1, "delayed": 1}
    assert snap.kpis["active_shipments"] == 3
    assert snap.kpis["on_time_delivery_pct"] == 100.0
    assert snap.kpis["high_risk_shipments"] == 2
    assert snap.kpis["potential_dnd_exposure_usd"] == 350.0


def test_low_severity_mismatch_does_not_make_a_shipment_at_risk():
    snap = analyze(feeds([shipment()], recon=[recon(severity="low")]), AS_OF)
    assert snap.statuses["SHP-000001"] == "on_schedule"


def test_recommendations_accumulate_lower_tiers():
    found, _ = findings_for(feeds([shipment(current_eta="2026-12-30")]))
    actions = recommend(found["FREIGHT_DELAY"])
    assert any("Escalate" in a for a in actions) and any("Confirm the revised ETA" in a for a in actions)
    medium, _ = findings_for(feeds([shipment(current_eta="2026-12-22")]))
    assert len(recommend(medium["FREIGHT_DELAY"])) < len(actions)
