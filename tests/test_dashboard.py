"""Smoke test: the Streamlit dashboard runs end to end on the synthetic demo without raising."""
from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


def test_dashboard_renders_demo_with_synthetic_banner_and_kpis():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception, at.exception
    assert at.title[0].value == "SupplyChain360 Control Tower"
    assert any("SYNTHETIC" in w.value for w in at.warning)
    labels = [m.label for m in at.metric]
    assert labels == ["Active shipments", "On-time delivery", "High-risk shipments", "Potential D&D exposure"]
    assert int(at.metric[0].value) > 0
    assert any("hash-chained events verified" in s.value for s in at.success)


def test_dashboard_acknowledge_button_records_event():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.text_input[1].set_value("qa-tester").run()
    ack = next(b for b in at.button if b.label == "Acknowledge")
    ack.click().run()
    assert not at.exception, at.exception
    frames = [df.value for df in at.dataframe]
    assert any("EXCEPTION_ACKNOWLEDGED" in frame.to_string() and "qa-tester" in frame.to_string() for frame in frames)
