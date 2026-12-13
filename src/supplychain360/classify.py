"""Automated exception classification.

Every rule here is a plain, inspectable threshold on a field of one of the
feeds. There is no learned model in this module: the control tower's job is to
combine signals that the upstream projects already computed, and to do so in a
way an operations manager can audit line by line.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from .feeds import FeedResult

FREIGHT_DELAY = "FREIGHT_DELAY"
PORT_CONGESTION = "PORT_CONGESTION"
DND_EXPOSURE = "DND_EXPOSURE"
DATA_MISMATCH = "DATA_MISMATCH"
INVENTORY_RISK = "INVENTORY_RISK"
PRODUCTION_DISRUPTION = "PRODUCTION_DISRUPTION"

EXCEPTION_TYPES = (
    FREIGHT_DELAY,
    PORT_CONGESTION,
    DND_EXPOSURE,
    DATA_MISMATCH,
    INVENTORY_RISK,
    PRODUCTION_DISRUPTION,
)

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
_ELEVATED = {"high", "critical"}


def normalize_level(level: str) -> str:
    """Map upstream risk levels onto the control tower's severity scale."""
    return "medium" if level == "moderate" else level


@dataclass(frozen=True)
class Rules:
    """Classification thresholds. All are configurable; defaults are documented in docs/methodology.md."""

    delay_min_days: int = 2          # ETA slip (days) at which a shipment counts as delayed
    delay_high_days: int = 5
    delay_critical_days: int = 10
    on_time_tolerance_days: int = 1  # delivered within planned date + tolerance counts as on time


@dataclass
class Finding:
    """One classified exception on one shipment."""

    shipment_id: str
    type: str
    severity: str
    detail: str
    source_feed: str
    key: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _d(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class SignalIndex:
    """Look-up tables over the signal feeds, built once per ingest."""

    def __init__(self, feeds: dict[str, FeedResult], as_of: date) -> None:
        self.as_of = as_of
        self.port: dict[str, dict[str, Any]] = {}
        self.containers_by_shipment: dict[str, list[dict[str, Any]]] = {}
        self.containers_by_id: dict[str, list[dict[str, Any]]] = {}
        self.recon_by_shipment: dict[str, list[dict[str, Any]]] = {}
        self.recon_by_po: dict[str, list[dict[str, Any]]] = {}
        self.materials_by_shipment: dict[str, list[dict[str, Any]]] = {}
        self.materials_by_po: dict[str, list[dict[str, Any]]] = {}

        current_period = as_of.strftime("%Y-%m")
        port_feed = feeds.get("port_risk")
        if port_feed and port_feed.available:
            by_port: dict[str, list[dict[str, Any]]] = {}
            for rec in port_feed.records:
                by_port.setdefault(rec["port_code"], []).append(rec)
            for code, recs in by_port.items():
                past = [r for r in recs if r["period"] <= current_period]
                # Prefer the most recent period not after as_of; fall back to the earliest forecast.
                self.port[code] = max(past, key=lambda r: r["period"]) if past else min(recs, key=lambda r: r["period"])

        container_feed = feeds.get("container_risk")
        if container_feed and container_feed.available:
            for rec in container_feed.records:
                self.containers_by_id.setdefault(rec["container_id"], []).append(rec)
                if rec.get("shipment_id"):
                    self.containers_by_shipment.setdefault(rec["shipment_id"], []).append(rec)

        recon_feed = feeds.get("reconciliation")
        if recon_feed and recon_feed.available:
            for rec in recon_feed.records:
                if rec.get("shipment_id"):
                    self.recon_by_shipment.setdefault(rec["shipment_id"], []).append(rec)
                elif rec.get("po_number"):
                    self.recon_by_po.setdefault(rec["po_number"], []).append(rec)

        material_feed = feeds.get("material_risk")
        if material_feed and material_feed.available:
            for rec in material_feed.records:
                for sid in rec.get("affected_shipment_ids", []):
                    self.materials_by_shipment.setdefault(sid, []).append(rec)
                for po in rec.get("affected_po_numbers", []):
                    self.materials_by_po.setdefault(po, []).append(rec)

    def containers_for(self, shipment: dict[str, Any]) -> list[dict[str, Any]]:
        """Container clocks for a shipment: by shipment id, else by container number.

        The container-number fallback only uses records that carry no shipment id,
        because container numbers are reused across voyages.
        """
        recs = list(self.containers_by_shipment.get(shipment["shipment_id"], []))
        if not recs and shipment.get("container_id"):
            recs = [c for c in self.containers_by_id.get(shipment["container_id"], []) if not c.get("shipment_id")]
        return recs

    def recon_for(self, shipment: dict[str, Any]) -> list[dict[str, Any]]:
        recs = list(self.recon_by_shipment.get(shipment["shipment_id"], []))
        if shipment.get("po_number"):
            recs += self.recon_by_po.get(shipment["po_number"], [])
        return recs

    def materials_for(self, shipment: dict[str, Any]) -> list[dict[str, Any]]:
        recs = list(self.materials_by_shipment.get(shipment["shipment_id"], []))
        seen = {r["sku"] for r in recs}
        for rec in self.materials_by_po.get(shipment.get("po_number") or "", []):
            if rec["sku"] not in seen:
                recs.append(rec)
                seen.add(rec["sku"])
        return recs


def eta_slip_days(shipment: dict[str, Any], as_of: date) -> int:
    """Days the shipment is running behind plan (0 when on or ahead of plan).

    Active shipments: current ETA minus planned ETA. An in-transit shipment
    whose ETA has already passed without an arrival is also counted as late by
    the number of days since its planned ETA, because a stale ETA is itself a
    visibility failure.
    Delivered shipments: delivered date minus planned delivery date.
    """
    if shipment["stage"] == "delivered":
        delivered = _d(shipment.get("delivered_date"))
        if delivered is None:
            return 0
        return max(0, (delivered - _d(shipment["planned_delivery"])).days)
    planned = _d(shipment["planned_eta"])
    slip = (_d(shipment["current_eta"]) - planned).days
    if shipment["stage"] == "in_transit" and _d(shipment["current_eta"]) < as_of:
        slip = max(slip, (as_of - planned).days)
    return max(0, slip)


def _delay_severity(days: int, rules: Rules) -> str:
    if days >= rules.delay_critical_days:
        return "critical"
    if days >= rules.delay_high_days:
        return "high"
    return "medium"


def classify_shipment(shipment: dict[str, Any], index: SignalIndex, rules: Rules = Rules()) -> list[Finding]:
    """Return every exception that applies to one shipment."""
    sid = shipment["shipment_id"]
    active = shipment["stage"] != "delivered"
    findings: list[Finding] = []

    # 1. Freight delay - from the shipment record itself.
    slip = eta_slip_days(shipment, index.as_of)
    if active and slip >= rules.delay_min_days:
        findings.append(Finding(
            sid, FREIGHT_DELAY, _delay_severity(slip, rules),
            f"Running {slip} day(s) behind planned ETA {shipment['planned_eta']} (current ETA {shipment['current_eta']}).",
            "shipments", metrics={"slip_days": slip},
        ))

    # 2. Port congestion - only while the cargo still has to move through the port.
    port = index.port.get(shipment["port_code"])
    if port and shipment["stage"] in ("in_transit", "at_port") and port["risk_level"] in _ELEVATED:
        drivers = "; ".join(port.get("drivers", [])[:3])
        findings.append(Finding(
            sid, PORT_CONGESTION, normalize_level(port["risk_level"]),
            f"Discharge port {shipment['port_code']} has {port['risk_level']} congestion risk "
            f"(score {port['risk_score']:.2f}, period {port['period']})." + (f" Drivers: {drivers}." if drivers else ""),
            "port_risk", metrics={"risk_score": port["risk_score"], "period": port["period"]},
        ))

    # 3. Detention & demurrage exposure - worst open clock on the shipment's container(s).
    if active:
        elevated = [c for c in index.containers_for(shipment) if c["risk_level"] in _ELEVATED]
        if elevated:
            worst = max(elevated, key=lambda c: (SEVERITY_ORDER[normalize_level(c["risk_level"])], -c["days_remaining"]))
            projected = round(sum(float(c.get("projected_charge_usd", 0.0)) for c in elevated), 2)
            accrued = round(sum(float(c.get("accrued_charge_usd", 0.0)) for c in elevated), 2)
            left = worst["days_remaining"]
            clock = f"expired {-left} day(s) ago" if left < 0 else f"{left} day(s) left"
            findings.append(Finding(
                sid, DND_EXPOSURE, normalize_level(worst["risk_level"]),
                f"Container {worst['container_id']} {worst['charge_type']} free time: {clock}. "
                f"Accrued ${accrued:,.2f}, projected ${projected:,.2f}.",
                "container_risk",
                metrics={"days_remaining": left, "accrued_charge_usd": accrued, "projected_charge_usd": projected},
            ))

    # 4. ERP/TMS data mismatches - one finding per upstream reconciliation exception.
    for rec in index.recon_for(shipment):
        findings.append(Finding(
            sid, DATA_MISMATCH, rec["severity"],
            f"{rec['type']}: {rec.get('detail') or 'no detail provided'}",
            "reconciliation", key=rec["exception_id"],
            metrics={"recon_type": rec["type"], "sku": rec.get("sku")},
        ))

    # 5. Inventory risk - the shipment feeds a material that is close to stocking out.
    inventory_hit = False
    if active:
        at_risk = [m for m in index.materials_for(shipment) if m["risk_level"] in _ELEVATED]
        if at_risk:
            inventory_hit = True
            worst_m = max(at_risk, key=lambda m: (SEVERITY_ORDER[normalize_level(m["risk_level"])], m.get("stockout_probability", 0.0)))
            skus = ", ".join(sorted(m["sku"] for m in at_risk))
            lines = sorted({line for m in at_risk for line in m.get("production_lines_at_risk", [])})
            stockout = worst_m.get("projected_stockout_date")
            findings.append(Finding(
                sid, INVENTORY_RISK, normalize_level(worst_m["risk_level"]),
                f"Carries material(s) at stockout risk: {skus}."
                + (f" Earliest projected stockout {stockout}." if stockout else "")
                + (f" Production lines: {', '.join(lines)}." if lines else ""),
                "material_risk",
                metrics={"skus": sorted(m["sku"] for m in at_risk), "production_lines": lines,
                         "stockout_probability": worst_m.get("stockout_probability")},
            ))

    # 6. Compound rule - a late or congestion-exposed shipment that carries an at-risk material.
    types = {f.type for f in findings}
    if inventory_hit and (FREIGHT_DELAY in types or PORT_CONGESTION in types):
        cause = "is delayed" if FREIGHT_DELAY in types else "is routed through a congested port"
        findings.append(Finding(
            sid, PRODUCTION_DISRUPTION, "critical",
            f"Shipment {cause} and carries material at stockout risk: production continuity is threatened.",
            "combined",
        ))
    return findings


def shipment_status(shipment: dict[str, Any], findings: list[Finding]) -> str:
    """Operational status shown on the control tower: delivered / delayed / at_risk / on_schedule."""
    if shipment["stage"] == "delivered":
        return "delivered"
    if any(f.type == FREIGHT_DELAY for f in findings):
        return "delayed"
    if any(SEVERITY_ORDER[f.severity] >= SEVERITY_ORDER["medium"] for f in findings):
        return "at_risk"
    return "on_schedule"


def max_severity(findings: list[Finding]) -> str | None:
    if not findings:
        return None
    return max((f.severity for f in findings), key=SEVERITY_ORDER.__getitem__)


def classify_all(
    shipments: list[dict[str, Any]], index: SignalIndex, rules: Rules = Rules()
) -> dict[str, list[Finding]]:
    """Classify every shipment. Returns ``{shipment_id: [Finding, ...]}`` (empty list when clean)."""
    return {s["shipment_id"]: classify_shipment(s, index, rules) for s in shipments}
