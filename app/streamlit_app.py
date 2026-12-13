"""SupplyChain360 Control Tower dashboard.

Run from the repository root:

    streamlit run app/streamlit_app.py

By default it shows the seeded SYNTHETIC demo world. Point it at a directory of
real feed files with the sidebar control, or set ``SC360_FEED_DIR``.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from supplychain360.__main__ import read_feed_dir  # noqa: E402
from supplychain360.classify import EXCEPTION_TYPES, SEVERITY_ORDER  # noqa: E402
from supplychain360.demo_data import DEMO_AS_OF, generate_world  # noqa: E402
from supplychain360.kpi import kpi_report_markdown  # noqa: E402
from supplychain360.protocols import PROTOCOLS, protocol_markdown  # noqa: E402
from supplychain360.tower import ControlTower, analyze, make_engine  # noqa: E402

STATUS_COLORS = {"on_schedule": "#2a9d8f", "at_risk": "#e9a23b", "delayed": "#d1495b"}
STATUS_LABELS = {"on_schedule": "On schedule", "at_risk": "At risk", "delayed": "Delayed"}

st.set_page_config(page_title="SupplyChain360 Control Tower", layout="wide")


@st.cache_resource
def get_tower() -> ControlTower:
    """One in-memory control tower per dashboard process (exceptions, workflow state, event history)."""
    return ControlTower(make_engine("sqlite://"))


def load_payloads(source: str, feed_dir: str) -> tuple[dict, date]:
    if source == "Synthetic demo":
        world = generate_world()
        return world.feeds, world.as_of
    path = Path(feed_dir)
    if not path.is_absolute():
        path = ROOT / path  # relative paths are resolved against the repository root
    return read_feed_dir(path), st.session_state.get("as_of", date.today())


# ------------------------------------------------------------------ sidebar
st.sidebar.header("Data source")
default_dir = os.environ.get("SC360_FEED_DIR", "")
source = st.sidebar.radio("Feeds", ["Synthetic demo", "Feed directory"], index=1 if default_dir else 0)
feed_dir = st.sidebar.text_input("Feed directory", value=default_dir or "data/sample",
                                 disabled=source == "Synthetic demo")
if source == "Feed directory":
    st.session_state["as_of"] = st.sidebar.date_input("As-of date", value=date.today())
actor = st.sidebar.text_input("Your name or initials (recorded in the event history)", value="demo-user")

tower = get_tower()
payloads, as_of = load_payloads(source, feed_dir)
snap = analyze(payloads, as_of)
# Persist (and write to the event history) only when the input actually changes, not on every UI rerun.
fingerprint = hashlib.sha256(json.dumps([payloads, as_of.isoformat()], sort_keys=True, default=str).encode()).hexdigest()
if getattr(tower, "ingested_fingerprint", None) != fingerprint:
    tower.ingest(payloads, as_of, actor="dashboard")
    tower.ingested_fingerprint = fingerprint

# ------------------------------------------------------------------- header
st.title("SupplyChain360 Control Tower")
if snap.data_label == "synthetic":
    st.warning("Illustrative demo: every shipment, carrier, material, risk level and dollar amount on this page is "
               "SYNTHETIC. Nothing here describes a real company or real performance.")
elif snap.data_label:
    st.info(f"Data label reported by the feeds: {snap.data_label}")

if not snap.ok:
    st.error(f"Cannot build the control tower view: {snap.error}")
    st.dataframe(pd.DataFrame(snap.feed_status), hide_index=True)
    st.stop()

down = [f["feed"] for f in snap.feed_status if not f["available"]]
if down:
    st.error("Feed(s) unavailable: " + ", ".join(down) + ". Exceptions that depend on them are NOT being detected.")

k = snap.kpis
c1, c2, c3, c4 = st.columns(4)
c1.metric("Active shipments", k["active_shipments"])
c2.metric("On-time delivery", "n/a" if k["on_time_delivery_pct"] is None else f"{k['on_time_delivery_pct']:.1f}%")
c3.metric("High-risk shipments", k["high_risk_shipments"])
c4.metric("Potential D&D exposure", f"${k['potential_dnd_exposure_usd']:,.0f}")
st.caption(f"As of {k['as_of']}. On-time delivery is measured on delivered shipments only. "
           "D&D exposure is the projected charge reported by the container-risk feed.")

# ------------------------------------------------------------ status + types
left, right = st.columns(2)
with left:
    st.subheader("Shipment status")
    fig = go.Figure(go.Bar(
        x=[k["status"][s] for s in STATUS_LABELS], y=list(STATUS_LABELS.values()), orientation="h",
        marker_color=[STATUS_COLORS[s] for s in STATUS_LABELS], text=[k["status"][s] for s in STATUS_LABELS],
        textposition="outside",
    ))
    fig.update_layout(height=260, margin=dict(l=10, r=40, t=10, b=10), yaxis=dict(autorange="reversed"),
                      xaxis_title="Active shipments")
    st.plotly_chart(fig, use_container_width=True)
with right:
    st.subheader("Open exceptions by type")
    fig = go.Figure(go.Bar(x=list(k["exceptions_by_type"].values()),
                           y=[PROTOCOLS[t]["title"] for t in EXCEPTION_TYPES], orientation="h", marker_color="#3d5a80"))
    fig.update_layout(height=260, margin=dict(l=10, r=20, t=10, b=10), yaxis=dict(autorange="reversed"),
                      xaxis_title="Exceptions")
    st.plotly_chart(fig, use_container_width=True)

# --------------------------------------------------------------- tabs
tab_exc, tab_ship, tab_signals, tab_protocols, tab_audit = st.tabs(
    ["Exception queue", "Shipments", "Upstream signals", "Protocols & reports", "Event history"])

with tab_exc:
    stored = tower.list_exceptions()
    table = pd.DataFrame(stored)
    if table.empty:
        st.success("No exceptions.")
    else:
        f1, f2, f3 = st.columns(3)
        types = f1.multiselect("Type", list(EXCEPTION_TYPES), default=[])
        severities = f2.multiselect("Severity", list(SEVERITY_ORDER), default=["critical", "high"])
        statuses = f3.multiselect("Status", ["open", "acknowledged", "resolved", "cleared"], default=["open", "acknowledged"])
        mask = pd.Series(True, index=table.index)
        if types:
            mask &= table["type"].isin(types)
        if severities:
            mask &= table["severity"].isin(severities)
        if statuses:
            mask &= table["status"].isin(statuses)
        view = table[mask].copy()
        view["rank"] = view["severity"].map(SEVERITY_ORDER)
        view = view.sort_values(["rank", "shipment_id"], ascending=[False, True])
        st.dataframe(view[["exception_id", "shipment_id", "type", "severity", "status", "detail"]],
                     hide_index=True, use_container_width=True)
        st.caption(f"{len(view)} of {len(table)} exceptions shown.")

        if not view.empty:
            chosen = st.selectbox("Exception to act on", view["exception_id"].tolist())
            row = next(e for e in stored if e["exception_id"] == chosen)
            st.markdown(f"**{PROTOCOLS[row['type']]['title']}** on `{row['shipment_id']}` ({row['severity']}, {row['status']})")
            st.write(row["detail"])
            st.markdown("**Recommended corrective actions**")
            for step in row["recommendations"]:
                st.markdown(f"- {step}")
            note = st.text_input("Note", key="note")
            b1, b2 = st.columns(2)
            if b1.button("Acknowledge", disabled=row["status"] != "open"):
                tower.acknowledge(chosen, actor or "unknown", note)
                st.rerun()
            if b2.button("Resolve", disabled=row["status"] not in ("open", "acknowledged")):
                tower.resolve(chosen, actor or "unknown", note)
                st.rerun()

with tab_ship:
    ships = pd.DataFrame(tower.list_shipments())
    ships["skus"] = ships["skus"].apply(lambda s: ", ".join(s) if isinstance(s, list) else "")
    wanted = st.multiselect("Status", ["on_schedule", "at_risk", "delayed", "delivered"],
                            default=["at_risk", "delayed"], key="ship_status")
    shown = ships[ships["status"].isin(wanted)] if wanted else ships
    st.dataframe(shown[["shipment_id", "po_number", "container_id", "carrier", "port_code", "stage", "planned_eta",
                        "current_eta", "status", "max_severity", "skus"]], hide_index=True, use_container_width=True)

with tab_signals:
    st.subheader("Feed status")
    st.dataframe(pd.DataFrame(snap.feed_status), hide_index=True, use_container_width=True)
    a, b = st.columns(2)
    with a:
        st.subheader("Port congestion risk")
        ports = pd.DataFrame(snap.feeds["port_risk"].records)
        if ports.empty:
            st.info("No port-risk feed.")
        else:
            st.dataframe(ports[["port_code", "port_name", "period", "risk_score", "risk_level"]]
                         .sort_values("risk_score", ascending=False), hide_index=True, use_container_width=True)
        st.subheader("ERP / TMS reconciliation exceptions")
        rec = pd.DataFrame(snap.feeds["reconciliation"].records)
        if rec.empty:
            st.info("No reconciliation feed.")
        else:
            st.dataframe(rec[["exception_id", "type", "severity", "po_number", "shipment_id", "detail"]],
                         hide_index=True, use_container_width=True)
    with b:
        st.subheader("Container free time")
        cont = pd.DataFrame(snap.feeds["container_risk"].records)
        if cont.empty:
            st.info("No container-risk feed.")
        else:
            cont["free time left"] = cont["days_remaining"].apply(lambda d: "Expired" if d < 0 else f"{d} day(s)")
            st.dataframe(cont.sort_values("days_remaining")[["container_id", "shipment_id", "charge_type",
                         "free time left", "risk_level", "projected_charge_usd"]], hide_index=True, use_container_width=True)
        st.subheader("Materials at stockout risk")
        mat = pd.DataFrame(snap.feeds["material_risk"].records)
        if mat.empty:
            st.info("No material-risk feed.")
        else:
            mat = mat[mat["risk_level"].isin(["high", "critical"])]
            st.dataframe(mat.sort_values("stockout_probability", ascending=False)[["sku", "risk_level", "days_of_cover",
                         "stockout_probability", "projected_stockout_date"]], hide_index=True, use_container_width=True)

with tab_protocols:
    st.subheader("Management KPI report")
    report = kpi_report_markdown(k, snap.feed_status, snap.data_label)
    st.download_button("Download KPI report (Markdown)", report, file_name=f"kpi_report_{k['as_of']}.md")
    st.subheader("Exception-management protocols")
    for exception_type in EXCEPTION_TYPES:
        with st.expander(PROTOCOLS[exception_type]["title"]):
            text = protocol_markdown(exception_type)
            st.download_button("Download protocol (Markdown)", text,
                               file_name=f"protocol_{exception_type.lower()}.md", key=f"dl_{exception_type}")
            st.markdown(text)

with tab_audit:
    check = tower.verify_chain()
    if check["ok"]:
        st.success(f"Event history intact: {check['events']} hash-chained events verified.")
    else:
        st.error(f"Event history has been altered at sequence {check['first_bad_seq']}.")
    ids = [s["shipment_id"] for s in tower.list_shipments()]
    pick = st.selectbox("Shipment", ["(all, latest 200)"] + ids)
    events = tower.events(limit=200) if pick.startswith("(") else tower.events(shipment_id=pick)
    log = pd.DataFrame(events)
    if log.empty:
        st.info("No events recorded for this shipment.")
    else:
        log["payload"] = log["payload"].apply(lambda p: "; ".join(f"{key}={val}" for key, val in p.items() if key != "feeds"))
        log["hash"] = log["hash"].str[:12]
        st.dataframe(log[["seq", "ts", "shipment_id", "event_type", "actor", "payload", "hash"]],
                     hide_index=True, use_container_width=True)

st.caption("SupplyChain360 is open-source software (MIT License). Decision support only: verify before acting.")
