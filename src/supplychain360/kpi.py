"""Management KPIs computed from one classified snapshot."""
from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from .classify import (
    EXCEPTION_TYPES,
    SEVERITY_ORDER,
    Finding,
    Rules,
    SignalIndex,
    eta_slip_days,
    max_severity,
    shipment_status,
)


def compute_kpis(
    shipments: list[dict[str, Any]],
    findings: dict[str, list[Finding]],
    index: SignalIndex,
    rules: Rules = Rules(),
) -> dict[str, Any]:
    """Headline numbers for the control tower.

    * ``active_shipments`` - shipments not yet delivered.
    * ``on_time_delivery_pct`` - share of *delivered* shipments that arrived no
      later than planned delivery + ``rules.on_time_tolerance_days``; ``None``
      when nothing has been delivered.
    * ``high_risk_shipments`` - active shipments whose worst exception is high
      or critical.
    * ``potential_dnd_exposure_usd`` - sum of projected detention/demurrage
      charges over the containers of active shipments, as reported by the
      container-risk feed (each container clock counted once).
    """
    active = [s for s in shipments if s["stage"] != "delivered"]
    delivered = [s for s in shipments if s["stage"] == "delivered" and s.get("delivered_date")]

    on_time = sum(1 for s in delivered if eta_slip_days(s, index.as_of) <= rules.on_time_tolerance_days)
    on_time_pct = round(100.0 * on_time / len(delivered), 1) if delivered else None

    status_counts = Counter(shipment_status(s, findings.get(s["shipment_id"], [])) for s in active)
    high_risk = 0
    for s in active:
        worst = max_severity(findings.get(s["shipment_id"], []))
        if worst and SEVERITY_ORDER[worst] >= SEVERITY_ORDER["high"]:
            high_risk += 1

    exposure = 0.0
    counted: set[tuple[str, str]] = set()
    for s in active:
        for c in index.containers_for(s):
            key = (c["container_id"], c["charge_type"])
            if key not in counted:
                counted.add(key)
                exposure += float(c.get("projected_charge_usd", 0.0))

    by_type = Counter(f.type for fs in findings.values() for f in fs)
    by_severity = Counter(f.severity for fs in findings.values() for f in fs)

    return {
        "as_of": index.as_of.isoformat(),
        "total_shipments": len(shipments),
        "active_shipments": len(active),
        "delivered_shipments": len(delivered),
        "on_time_delivery_pct": on_time_pct,
        "high_risk_shipments": high_risk,
        "potential_dnd_exposure_usd": round(exposure, 2),
        "status": {k: status_counts.get(k, 0) for k in ("on_schedule", "at_risk", "delayed")},
        "exceptions_total": sum(by_type.values()),
        "exceptions_by_type": {t: by_type.get(t, 0) for t in EXCEPTION_TYPES},
        "exceptions_by_severity": {s: by_severity.get(s, 0) for s in SEVERITY_ORDER},
    }


def kpi_report_markdown(kpis: dict[str, Any], feed_status: list[dict[str, Any]], data_label: str | None = None) -> str:
    """A short management report that can be saved or e-mailed as-is."""
    pct = "n/a" if kpis["on_time_delivery_pct"] is None else f"{kpis['on_time_delivery_pct']:.1f}%"
    lines = [
        f"# SupplyChain360 KPI report - {kpis['as_of']}",
        "",
    ]
    if data_label:
        lines += [f"> Data label: **{data_label}**", ""]
    lines += [
        "| KPI | Value |",
        "|---|---|",
        f"| Active shipments | {kpis['active_shipments']} |",
        f"| On-time delivery (delivered shipments) | {pct} |",
        f"| High-risk shipments | {kpis['high_risk_shipments']} |",
        f"| Potential D&D exposure | ${kpis['potential_dnd_exposure_usd']:,.2f} |",
        f"| On schedule / at risk / delayed | {kpis['status']['on_schedule']} / {kpis['status']['at_risk']} / {kpis['status']['delayed']} |",
        f"| Open exceptions | {kpis['exceptions_total']} |",
        "",
        "## Exceptions by type",
        "",
        "| Type | Count |",
        "|---|---|",
    ]
    lines += [f"| {t} | {n} |" for t, n in kpis["exceptions_by_type"].items()]
    lines += ["", "## Feed status", "", "| Feed | Available | Accepted | Rejected | Duplicates dropped | Note |", "|---|---|---|---|---|---|"]
    for fs in feed_status:
        lines.append(
            f"| {fs['feed']} | {'yes' if fs['available'] else 'NO'} | {fs['accepted']} | {fs['rejected']} | "
            f"{fs['duplicates_dropped']} | {fs['error'] or ''} |"
        )
    return "\n".join(lines) + "\n"


def parse_as_of(value: str | date | None) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(value) if value else date.today()
