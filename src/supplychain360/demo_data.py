"""Seeded SYNTHETIC demo world.

Everything produced here is fictional: shipments, carriers, containers,
materials, risk levels and charges. It exists to demonstrate the control
tower and to measure, under controlled conditions, how exception detection
degrades when upstream feeds are incomplete, stale or malformed.

The generator writes the ground-truth exception labels itself, straight from
the latent variables it samples (see ``_truth_for``). That labelling code is
deliberately separate from ``classify.py`` so that the zero-defect validation
run is a cross-check between two independent implementations of the rules.
"""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

DEMO_AS_OF = date(2026, 12, 12)
DEMO_SEED = 9  # chosen only because this world contains every exception type; see docs/methodology.md
DATA_LABEL = "synthetic"

PORTS = {
    "USLAX": "Los Angeles", "USLGB": "Long Beach", "USNYC": "New York / New Jersey", "USSAV": "Savannah",
    "USHOU": "Houston", "USSEA": "Seattle", "USTIW": "Tacoma", "USOAK": "Oakland",
    "USCHS": "Charleston", "USORF": "Norfolk",
}
ORIGINS = ["CNSHA", "CNNGB", "VNSGN", "KRPUS", "DEHAM", "INNSA", "MXZLO", "TWKHH"]
CARRIERS = ["Carrier A (illustrative)", "Carrier B (illustrative)", "Carrier C (illustrative)"]
DESTINATIONS = ["Plant 1 - Ohio", "Plant 2 - Tennessee", "Plant 3 - Texas", "DC - Illinois"]
LINES = ["LINE-A", "LINE-B", "LINE-C", "LINE-D"]
RECON_TYPES = ["missing_in_erp", "missing_in_tms", "duplicate", "quantity_mismatch", "date_mismatch", "unreceipted_delivery"]
PER_DIEM_USD = {"demurrage": 175.0, "detention": 125.0}  # illustrative flat rates, not any carrier's tariff
_LEVELS = ["low", "moderate", "high", "critical"]


@dataclass
class DefectRates:
    """Probabilities of each injected feed defect (per record)."""

    drop: float = 0.0       # record silently missing from a signal feed
    stale_eta: float = 0.0  # shipment's current ETA not updated (still equals planned ETA)
    noise: float = 0.0      # container clock off by one day (feed one day out of date)
    malformed: float = 0.0  # record structurally invalid (must be quarantined, not crash the pipeline)
    duplicate: float = 0.0  # record repeated in the feed (must not be double counted)

    @classmethod
    def uniform(cls, p: float) -> "DefectRates":
        return cls(drop=p, stale_eta=p, noise=p, malformed=p, duplicate=p)


@dataclass
class DemoWorld:
    as_of: date
    feeds: dict[str, dict[str, Any]]
    truth: dict[str, dict[str, str]] = field(default_factory=dict)  # shipment_id -> {exception type: severity}


def dnd_level(days_remaining: int) -> str:
    """Illustrative free-time thresholds: expired = critical, <=1 day = high, 2-3 = moderate, else low."""
    if days_remaining < 0:
        return "critical"
    if days_remaining <= 1:
        return "high"
    if days_remaining <= 3:
        return "moderate"
    return "low"


def _truth_for(stage: str, delay: int, port_level: str, dnd: str | None, recon_sev: str | None,
               material_levels: list[str]) -> dict[str, str]:
    """Ground truth written from latent variables, independently of classify.py."""
    labels: dict[str, str] = {}
    active = stage != "delivered"
    if active and delay >= 2:
        labels["FREIGHT_DELAY"] = "critical" if delay >= 10 else "high" if delay >= 5 else "medium"
    if stage in ("in_transit", "at_port") and port_level in ("high", "critical"):
        labels["PORT_CONGESTION"] = port_level
    if active and dnd in ("high", "critical"):
        labels["DND_EXPOSURE"] = dnd
    if recon_sev is not None:
        labels["DATA_MISMATCH"] = recon_sev
    if active and any(level in ("high", "critical") for level in material_levels):
        labels["INVENTORY_RISK"] = "critical" if "critical" in material_levels else "high"
    if "INVENTORY_RISK" in labels and ("FREIGHT_DELAY" in labels or "PORT_CONGESTION" in labels):
        labels["PRODUCTION_DISRUPTION"] = "critical"
    return labels


def generate_world(seed: int = DEMO_SEED, n_shipments: int = 300, n_materials: int = 40, as_of: date = DEMO_AS_OF) -> DemoWorld:
    """Build a clean (defect-free) synthetic world and its ground-truth labels."""
    rng = random.Random(seed)
    iso = date.isoformat
    period = as_of.strftime("%Y-%m")

    port_level = {code: rng.choices(_LEVELS, weights=[50, 20, 20, 10])[0] for code in PORTS}
    score_band = {"low": (0.05, 0.30), "moderate": (0.30, 0.55), "high": (0.55, 0.80), "critical": (0.80, 0.98)}
    ports = [{
        "port_code": code, "port_name": name, "period": period,
        "risk_score": round(rng.uniform(*score_band[port_level[code]]), 3),
        "risk_level": port_level[code], "alert": port_level[code] in ("high", "critical"),
        "drivers": ["synthetic demo signal"] if port_level[code] in ("high", "critical") else [],
    } for code, name in PORTS.items()]

    skus = [f"SKU-{i:04d}" for i in range(1, n_materials + 1)]
    material_level = {sku: rng.choices(_LEVELS, weights=[60, 20, 12, 8])[0] for sku in skus}

    shipments: list[dict[str, Any]] = []
    containers: list[dict[str, Any]] = []
    recon: list[dict[str, Any]] = []
    affected: dict[str, list[tuple[str, str]]] = {sku: [] for sku in skus}
    truth: dict[str, dict[str, str]] = {}

    for i in range(1, n_shipments + 1):
        sid, po = f"SHP-{i:06d}", f"PO-{10000 + i}"
        stage = rng.choices(["delivered", "in_transit", "at_port", "gate_out"], weights=[35, 35, 15, 15])[0]
        port = rng.choice(list(PORTS))
        delay = 0 if rng.random() < 0.75 else rng.choice([1, 1, 2, 2, 3, 3, 4, 5, 6, 7, 9, 11, 14])
        if stage == "in_transit":
            planned_eta = as_of + timedelta(days=rng.randint(1, 25))
        elif stage == "at_port":
            planned_eta = as_of - timedelta(days=rng.randint(0, 6))
        elif stage == "gate_out":
            planned_eta = as_of - timedelta(days=rng.randint(3, 12))
        else:
            planned_eta = as_of - timedelta(days=rng.randint(8, 40))
        planned_delivery = planned_eta + timedelta(days=4)
        container_id = f"DEMU{rng.randint(1000000, 9999999)}"
        carried = sorted(rng.sample(skus, rng.randint(1, 3)))

        shipments.append({
            "shipment_id": sid, "po_number": po, "container_id": container_id, "carrier": rng.choice(CARRIERS),
            "origin": rng.choice(ORIGINS), "port_code": port, "destination": rng.choice(DESTINATIONS),
            "skus": carried, "stage": stage, "planned_eta": iso(planned_eta),
            "current_eta": iso(planned_eta + timedelta(days=delay)), "planned_delivery": iso(planned_delivery),
            "delivered_date": iso(planned_delivery + timedelta(days=delay)) if stage == "delivered" else None,
        })

        dnd: str | None = None
        if stage in ("at_port", "gate_out"):
            charge_type = "demurrage" if stage == "at_port" else "detention"
            days_remaining = rng.randint(-4, 7)
            dnd = dnd_level(days_remaining)
            rate = PER_DIEM_USD[charge_type]
            accrued = max(0, -days_remaining) * rate
            # Illustrative projection: charges if the container moves three days from now.
            projected = max(0, 3 - days_remaining) * rate
            containers.append({
                "container_id": container_id, "shipment_id": sid, "carrier": shipments[-1]["carrier"], "port_code": port,
                "charge_type": charge_type, "free_time_expires": iso(as_of + timedelta(days=days_remaining)),
                "days_remaining": days_remaining, "risk_level": dnd,
                "accrued_charge_usd": accrued, "projected_charge_usd": projected,
            })

        recon_sev: str | None = None
        if rng.random() < 0.08:
            recon_sev = rng.choice(["low", "medium", "high"])
            rtype = rng.choice(RECON_TYPES)
            by_po_only = rng.random() < 0.3
            recon.append({
                "exception_id": f"EXC-{len(recon) + 1:06d}", "type": rtype, "severity": recon_sev,
                "po_number": po, "shipment_id": None if by_po_only else sid, "sku": carried[0],
                "detail": f"Synthetic {rtype.replace('_', ' ')} on {po}.",
            })

        if stage != "delivered":
            for sku in carried:
                affected[sku].append((sid, po))

        truth[sid] = _truth_for(stage, delay, port_level[port], dnd, recon_sev, [material_level[s] for s in carried])

    materials = []
    for sku in skus:
        level = material_level[sku]
        cover = {"low": (25, 60), "moderate": (12, 25), "high": (5, 12), "critical": (0, 5)}[level]
        days_of_cover = round(rng.uniform(*cover), 1)
        probability = {"low": (0.0, 0.15), "moderate": (0.15, 0.4), "high": (0.4, 0.75), "critical": (0.75, 0.99)}[level]
        elevated = level in ("high", "critical")
        materials.append({
            "sku": sku, "description": f"Synthetic component {sku[-4:]}", "on_hand": float(rng.randint(50, 5000)),
            "safety_stock": float(rng.randint(100, 800)), "days_of_cover": days_of_cover,
            "projected_stockout_date": iso(as_of + timedelta(days=int(days_of_cover))) if elevated else None,
            "stockout_probability": round(rng.uniform(*probability), 3), "risk_level": level,
            "affected_po_numbers": [po for _, po in affected[sku]],
            "affected_shipment_ids": [sid for sid, _ in affected[sku]],
            "production_lines_at_risk": sorted(rng.sample(LINES, rng.randint(1, 2))) if elevated else [],
        })

    stamp = f"{as_of.isoformat()}T00:00:00+00:00"
    feeds = {
        "shipments": {"schema": "supplychain360.shipments/v1", "generated_at": stamp, "data_label": DATA_LABEL, "shipments": shipments},
        "port_risk": {"schema": "portwatch.port_risk/v1", "generated_at": stamp, "data_label": DATA_LABEL, "ports": ports},
        "container_risk": {"schema": "freightcostguard.container_risk/v1", "generated_at": stamp, "as_of": as_of.isoformat(),
                           "data_label": DATA_LABEL, "containers": containers},
        "reconciliation": {"schema": "erptmsbridge.reconciliation/v1", "generated_at": stamp, "data_label": DATA_LABEL,
                           "summary": {"purchase_orders": n_shipments, "shipments": n_shipments, "exceptions": len(recon)},
                           "exceptions": recon},
        "material_risk": {"schema": "inventoryshield.material_risk/v1", "generated_at": stamp, "as_of": as_of.isoformat(),
                          "data_label": DATA_LABEL, "materials": materials},
    }
    return DemoWorld(as_of=as_of, feeds=feeds, truth=truth)


_LIST_KEYS = {"port_risk": "ports", "container_risk": "containers", "reconciliation": "exceptions", "material_risk": "materials"}


def _break(record: dict[str, Any], rng: random.Random) -> Any:
    """Return a structurally invalid version of ``record``."""
    choice = rng.randrange(4)
    if choice == 0:
        return "corrupted-row"
    broken = dict(record)
    if choice == 1:
        broken.pop(next(iter(broken)))          # drop the identifying field
    elif choice == 2:
        for key in ("risk_level", "severity"):
            if key in broken:
                broken[key] = "UNKNOWN"
                break
        else:
            broken.pop(next(iter(broken)))
    else:
        for key in ("days_remaining", "risk_score", "risk_level", "severity"):
            if key in broken:
                broken[key] = None
                break
    return broken


def inject_defects(world: DemoWorld, rates: DefectRates, seed: int = 0) -> dict[str, dict[str, Any]]:
    """Return a defective copy of ``world.feeds``. The world (and its truth) is not modified."""
    rng = random.Random(seed)
    feeds = copy.deepcopy(world.feeds)

    for shipment in feeds["shipments"]["shipments"]:
        if shipment["stage"] != "delivered" and rng.random() < rates.stale_eta:
            shipment["current_eta"] = shipment["planned_eta"]

    for name, list_key in _LIST_KEYS.items():
        out: list[Any] = []
        for record in feeds[name][list_key]:
            if rng.random() < rates.drop:
                continue
            if rng.random() < rates.malformed:
                out.append(_break(record, rng))
                continue
            if name == "container_risk" and rng.random() < rates.noise:
                record["days_remaining"] += rng.choice([-1, 1])
                record["risk_level"] = dnd_level(record["days_remaining"])
            out.append(record)
            if rng.random() < rates.duplicate:
                out.append(copy.deepcopy(record))
        feeds[name][list_key] = out
    return feeds


def corrupt_top_level(feeds: dict[str, dict[str, Any]], seed: int) -> dict[str, Any]:
    """Break whole feeds (missing, wrong schema, wrong shape) to exercise degraded mode."""
    rng = random.Random(seed)
    out: dict[str, Any] = copy.deepcopy(feeds)
    for name, list_key in _LIST_KEYS.items():
        roll = rng.random()
        if roll < 0.15:
            out.pop(name)
        elif roll < 0.30:
            out[name]["schema"] = "unknown.schema/v9"
        elif roll < 0.40:
            out[name][list_key] = {"not": "a list"}
        elif roll < 0.50:
            out[name] = ["not", "an", "object"]
        elif roll < 0.60:
            out[name] = None
    return out
