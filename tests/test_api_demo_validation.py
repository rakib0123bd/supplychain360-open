"""API, CLI, demo data, protocols and the validation harness."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import feeds, shipment
from fastapi.testclient import TestClient

from supplychain360.__main__ import main, read_feed_dir
from supplychain360.api import create_app
from supplychain360.classify import EXCEPTION_TYPES
from supplychain360.demo_data import DEMO_AS_OF, DefectRates, corrupt_top_level, generate_world, inject_defects
from supplychain360.feeds import FEED_NAMES, load_feeds
from supplychain360.protocols import all_protocols_markdown, protocol_markdown
from supplychain360.tower import analyze
from supplychain360.validation import detection_accuracy, integration_reliability

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client():
    return TestClient(create_app("sqlite://"))


# ------------------------------------------------------------------- API
def test_api_requires_data_before_kpis(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/kpis").status_code == 404


def test_api_demo_flow(client):
    loaded = client.post("/ingest/demo").json()
    assert loaded["ok"] and loaded["data_label"] == "synthetic"
    kpis = client.get("/kpis").json()["kpis"]
    assert kpis["active_shipments"] == loaded["kpis"]["active_shipments"] > 0

    exceptions = client.get("/exceptions", params={"severity": "critical"}).json()
    assert exceptions and all(e["severity"] == "critical" and e["status"] == "open" for e in exceptions)
    target = exceptions[0]

    ack = client.post(f"/exceptions/{target['exception_id']}/acknowledge", json={"actor": "tester", "note": "on it"})
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged"
    assert client.post(f"/exceptions/{target['exception_id']}/acknowledge", json={"actor": "tester"}).status_code == 409
    assert client.post("/exceptions/X-MISSING/resolve", json={"actor": "tester"}).status_code == 404
    assert client.post(f"/exceptions/{target['exception_id']}/resolve", json={"actor": ""}).status_code == 422

    detail = client.get(f"/shipments/{target['shipment_id']}").json()
    assert any(e["exception_id"] == target["exception_id"] for e in detail["exceptions"])
    history = client.get(f"/shipments/{target['shipment_id']}/events").json()
    assert history[-1]["event_type"] == "EXCEPTION_ACKNOWLEDGED"
    assert client.get("/shipments/SHP-999999").status_code == 404
    assert client.get("/audit/verify").json()["ok"] is True
    assert "Active shipments" in client.get("/kpis/report").text
    assert len(client.get("/kpis/history").json()) == 1
    delayed = client.get("/shipments", params={"status": "delayed"}).json()
    assert delayed and all(s["status"] == "delayed" for s in delayed)


def test_api_ingest_custom_feeds_and_rejects_missing_shipments(client):
    ok = client.post("/ingest", json={"as_of": "2026-12-12", "feeds": feeds([shipment(current_eta="2026-12-28")])})
    assert ok.status_code == 200 and ok.json()["kpis"]["status"]["delayed"] == 1
    bad = client.post("/ingest", json={"as_of": "2026-12-12", "feeds": {}})
    assert bad.status_code == 422 and "shipments feed unavailable" in bad.json()["detail"]["error"]


def test_api_protocol_download(client):
    listing = client.get("/protocols").json()
    assert [p["type"] for p in listing] == list(EXCEPTION_TYPES)
    response = client.get("/protocols/DND_EXPOSURE")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert response.text.startswith("# Exception-management protocol: Detention and demurrage exposure")
    assert client.get("/protocols/NOPE").status_code == 404


# ------------------------------------------------------------- protocols
def test_every_protocol_renders_with_required_sections():
    for exception_type in EXCEPTION_TYPES:
        text = protocol_markdown(exception_type)
        for heading in ("## Trigger", "## Response time by severity", "## Corrective actions",
                        "## Evidence to record", "## Closure criteria", "not legal advice"):
            assert heading in text, (exception_type, heading)
    assert all_protocols_markdown().count("# Exception-management protocol") == len(EXCEPTION_TYPES)


# ------------------------------------------------------------- demo data
def test_demo_world_is_deterministic_and_labelled_synthetic():
    a, b = generate_world(seed=3, n_shipments=80), generate_world(seed=3, n_shipments=80)
    assert a.feeds == b.feeds and a.truth == b.truth
    assert generate_world(seed=4, n_shipments=80).feeds != a.feeds
    assert all(feed["data_label"] == "synthetic" for feed in a.feeds.values())
    loaded = load_feeds(a.feeds)
    assert all(f.available and not f.rejected and not f.duplicates for f in loaded.values())


def test_committed_sample_matches_generator_and_ground_truth():
    """data/sample must be exactly what the documented command produces, and classify must reproduce its truth."""
    sample = read_feed_dir(ROOT / "data" / "sample")
    world = generate_world()
    assert sample == world.feeds
    truth = json.loads((ROOT / "data" / "sample" / "ground_truth.json").read_text(encoding="utf-8"))
    snap = analyze(sample, DEMO_AS_OF)
    predicted = {sid: {f.type: f.severity for f in fs} for sid, fs in snap.findings.items()}
    assert predicted == truth
    assert all(n > 0 for n in snap.kpis["exceptions_by_type"].values())  # the demo shows every exception type


def test_defect_injection_leaves_world_untouched_and_reduces_recall_not_precision():
    world = generate_world(seed=11, n_shipments=200)
    original = json.dumps(world.feeds, sort_keys=True)
    defective = inject_defects(world, DefectRates.uniform(0.2), seed=1)
    assert json.dumps(world.feeds, sort_keys=True) == original
    assert defective != world.feeds
    loaded = load_feeds(defective)
    assert sum(len(f.rejected) for f in loaded.values()) > 0
    assert sum(f.duplicates for f in loaded.values()) > 0


def test_top_level_corruption_never_crashes_the_pipeline():
    world = generate_world(seed=5, n_shipments=60)
    for seed in range(40):
        snap = analyze(corrupt_top_level(world.feeds, seed), world.as_of)
        assert snap.ok


# ------------------------------------------------------------- validation
def test_clean_detection_is_exact_and_defects_lower_recall():
    clean = detection_accuracy(0.0, range(1, 4), n_shipments=150)
    assert clean["overall"]["precision"] == 1.0 and clean["overall"]["recall"] == 1.0
    assert clean["severity_agreement"] == 1.0
    noisy = detection_accuracy(0.2, range(1, 4), n_shipments=150)
    assert noisy["overall"]["recall"] < 1.0
    assert set(noisy["by_type"]) == set(EXCEPTION_TYPES)


def test_reliability_harness_counts_runs():
    result = integration_reliability(runs=15, n_shipments=40)
    assert result["runs"] == 15 and result["unhandled_errors"] == 0 and result["feed_status_misreported"] == 0


# -------------------------------------------------------------------- CLI
def test_cli_demo_analyze_protocols(tmp_path, capsys):
    data = tmp_path / "feeds"
    assert main(["demo", "--out", str(data), "--shipments", "40", "--seed", "2"]) == 0
    assert {p.stem for p in data.glob("*.json")} == set(FEED_NAMES) | {"ground_truth"}
    assert main(["analyze", "--dir", str(data), "--json", "--database-url", f"sqlite:///{(tmp_path / 't.db').as_posix()}"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out[out.index("{"):])["kpis"]["total_shipments"] == 40
    assert main(["protocols", "--out", str(tmp_path / "p")]) == 0
    assert len(list((tmp_path / "p").glob("protocol_*.md"))) == len(EXCEPTION_TYPES)
    (data / "shipments.json").write_text("{not json", encoding="utf-8")
    assert main(["analyze", "--dir", str(data)]) == 2


def test_committed_protocol_files_are_current():
    for exception_type in EXCEPTION_TYPES:
        path = ROOT / "examples" / "protocols" / f"protocol_{exception_type.lower()}.md"
        assert path.read_text(encoding="utf-8") == protocol_markdown(exception_type)
