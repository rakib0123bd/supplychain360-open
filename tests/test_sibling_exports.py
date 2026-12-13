"""Format compatibility with the example exports committed in the four sibling repositories."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from conftest import feeds, shipment

from supplychain360.feeds import SIGNAL_FEEDS, load_feed
from supplychain360.tower import analyze

EXPORTS = Path(__file__).resolve().parents[1] / "examples" / "sibling_exports"


def read(name: str) -> dict:
    return json.loads((EXPORTS / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("feed", SIGNAL_FEEDS)
def test_every_record_of_each_sibling_export_is_accepted(feed):
    result = load_feed(feed, read(feed))
    assert result.available, result.error
    assert result.rejected == [] and result.duplicates == 0
    assert len(result.records) > 0


def test_data_labels_are_carried_through():
    labels = {feed: load_feed(feed, read(feed)).data_label for feed in SIGNAL_FEEDS}
    assert labels == {"port_risk": "public", "container_risk": "synthetic",
                      "reconciliation": "synthetic", "material_risk": "synthetic"}


def test_pipeline_runs_on_sibling_exports_and_reports_a_mixed_label():
    """The identifiers do not join across the four files, so only robustness is checked here."""
    payloads = {**{feed: read(feed) for feed in SIGNAL_FEEDS},
                "shipments": feeds([shipment()])["shipments"]}
    snap = analyze(payloads, date(2026, 12, 12))
    assert snap.ok and all(status["available"] for status in snap.feed_status)
    assert snap.data_label == "mixed: public, synthetic"
