"""Feed contracts and tolerant loaders for the upstream signal files.

SupplyChain360 does not import code from the sibling projects. It consumes the
JSON files they export, each identified by a ``schema`` string:

==================  =====================================  ===================
feed name           schema                                 produced by
==================  =====================================  ===================
``shipments``       supplychain360.shipments/v1            TMS / ERP-TMS Bridge
``port_risk``       portwatch.port_risk/v1                 PortWatch
``container_risk``  freightcostguard.container_risk/v1     FreightCostGuard
``reconciliation``  erptmsbridge.reconciliation/v1         ERP-TMS Bridge
``material_risk``   inventoryshield.material_risk/v1       InventoryShield
==================  =====================================  ===================

Loading never raises on bad input. A feed that cannot be used at all is
returned with ``available=False``; individual bad records are quarantined in
``rejected`` and the remaining records are still used. This is what lets the
control tower keep running in degraded mode when one upstream system is down.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from jsonschema import Draft202012Validator

RISK_LEVELS = ["low", "moderate", "high", "critical"]
STAGES = ["in_transit", "at_port", "gate_out", "delivered"]

_DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
_NULLABLE_DATE = {"anyOf": [_DATE, {"type": "null"}]}
_NULLABLE_STR = {"type": ["string", "null"]}
_STR = {"type": "string", "minLength": 1}

FEED_SPECS: dict[str, dict[str, Any]] = {
    "shipments": {
        "schema": "supplychain360.shipments/v1",
        "list_key": "shipments",
        "key": ("shipment_id",),
        "date_fields": ("planned_eta", "current_eta", "planned_delivery", "delivered_date"),
        "record": {
            "type": "object",
            "required": ["shipment_id", "port_code", "stage", "planned_eta", "current_eta", "planned_delivery"],
            "properties": {
                "shipment_id": _STR,
                "po_number": _NULLABLE_STR,
                "container_id": _NULLABLE_STR,
                "carrier": _NULLABLE_STR,
                "origin": _NULLABLE_STR,
                "port_code": _STR,
                "destination": _NULLABLE_STR,
                "skus": {"type": "array", "items": {"type": "string"}},
                "stage": {"enum": STAGES},
                "planned_eta": _DATE,
                "current_eta": _DATE,
                "planned_delivery": _DATE,
                "delivered_date": _NULLABLE_DATE,
            },
        },
    },
    "port_risk": {
        "schema": "portwatch.port_risk/v1",
        "list_key": "ports",
        "key": ("port_code", "period"),
        "date_fields": (),
        "record": {
            "type": "object",
            "required": ["port_code", "period", "risk_score", "risk_level"],
            "properties": {
                "port_code": _STR,
                "port_name": _NULLABLE_STR,
                "period": {"type": "string", "pattern": r"^\d{4}-\d{2}$"},
                "risk_score": {"type": "number", "minimum": 0, "maximum": 1},
                "risk_level": {"enum": RISK_LEVELS},
                "alert": {"type": "boolean"},
                "drivers": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    "container_risk": {
        "schema": "freightcostguard.container_risk/v1",
        "list_key": "containers",
        "key": ("container_id", "charge_type"),
        "date_fields": ("free_time_expires",),
        "record": {
            "type": "object",
            "required": ["container_id", "charge_type", "days_remaining", "risk_level"],
            "properties": {
                "container_id": _STR,
                "shipment_id": _NULLABLE_STR,
                "carrier": _NULLABLE_STR,
                "port_code": _NULLABLE_STR,
                "charge_type": {"enum": ["demurrage", "detention"]},
                "free_time_expires": _NULLABLE_DATE,
                "days_remaining": {"type": "integer"},
                "risk_level": {"enum": RISK_LEVELS},
                "accrued_charge_usd": {"type": "number", "minimum": 0},
                "projected_charge_usd": {"type": "number", "minimum": 0},
            },
        },
    },
    "reconciliation": {
        "schema": "erptmsbridge.reconciliation/v1",
        "list_key": "exceptions",
        "key": ("exception_id",),
        "date_fields": (),
        "record": {
            "type": "object",
            "required": ["exception_id", "type", "severity"],
            "properties": {
                "exception_id": _STR,
                "type": _STR,
                "severity": {"enum": ["low", "medium", "high"]},
                "po_number": _NULLABLE_STR,
                "shipment_id": _NULLABLE_STR,
                "sku": _NULLABLE_STR,
                "detail": _NULLABLE_STR,
            },
        },
    },
    "material_risk": {
        "schema": "inventoryshield.material_risk/v1",
        "list_key": "materials",
        "key": ("sku",),
        "date_fields": ("projected_stockout_date",),
        "record": {
            "type": "object",
            "required": ["sku", "risk_level"],
            "properties": {
                "sku": _STR,
                "description": _NULLABLE_STR,
                "on_hand": {"type": "number"},
                "safety_stock": {"type": "number"},
                "days_of_cover": {"type": ["number", "null"]},
                "projected_stockout_date": _NULLABLE_DATE,
                "stockout_probability": {"type": "number", "minimum": 0, "maximum": 1},
                "risk_level": {"enum": RISK_LEVELS},
                "affected_po_numbers": {"type": "array", "items": {"type": "string"}},
                "affected_shipment_ids": {"type": "array", "items": {"type": "string"}},
                "production_lines_at_risk": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
}

FEED_NAMES = tuple(FEED_SPECS)
SIGNAL_FEEDS = tuple(n for n in FEED_NAMES if n != "shipments")
_VALIDATORS = {name: Draft202012Validator(spec["record"]) for name, spec in FEED_SPECS.items()}


@dataclass
class FeedResult:
    """Outcome of loading one feed."""

    name: str
    available: bool
    records: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    duplicates: int = 0
    error: str | None = None
    data_label: str | None = None

    def status(self) -> dict[str, Any]:
        return {
            "feed": self.name,
            "available": self.available,
            "accepted": len(self.records),
            "rejected": len(self.rejected),
            "duplicates_dropped": self.duplicates,
            "error": self.error,
            "data_label": self.data_label,
        }


def _schema_compatible(found: Any, expected: str) -> bool:
    """Same schema family and same major version (``name/vN``)."""
    return isinstance(found, str) and found.strip() == expected


def _bad_date(record: dict[str, Any], fields: tuple[str, ...]) -> str | None:
    for name in fields:
        value = record.get(name)
        if value is None:
            continue
        try:
            date.fromisoformat(value)
        except (TypeError, ValueError):
            return f"{name}: not a valid calendar date ({value!r})"
    return None


def load_feed(name: str, payload: Any) -> FeedResult:
    """Validate ``payload`` against the contract for feed ``name``.

    Never raises for bad data. Unknown feed names are a programming error and
    do raise ``KeyError``.
    """
    spec = FEED_SPECS[name]
    if payload is None:
        return FeedResult(name, False, error="feed not provided")
    if not isinstance(payload, dict):
        return FeedResult(name, False, error=f"top level must be an object, got {type(payload).__name__}")
    if not _schema_compatible(payload.get("schema"), spec["schema"]):
        return FeedResult(
            name, False, error=f"schema mismatch: expected {spec['schema']!r}, got {payload.get('schema')!r}"
        )
    items = payload.get(spec["list_key"])
    if not isinstance(items, list):
        return FeedResult(name, False, error=f"'{spec['list_key']}' must be a list")

    result = FeedResult(name, True, data_label=payload.get("data_label") if isinstance(payload.get("data_label"), str) else None)
    validator = _VALIDATORS[name]
    seen: set[tuple[Any, ...]] = set()
    for index, record in enumerate(items):
        if not isinstance(record, dict):
            result.rejected.append({"index": index, "reason": f"record is {type(record).__name__}, not an object"})
            continue
        error = next(iter(validator.iter_errors(record)), None)
        if error is not None:
            where = "/".join(str(p) for p in error.absolute_path) or "(record)"
            result.rejected.append({"index": index, "reason": f"{where}: {error.message}"[:300]})
            continue
        date_problem = _bad_date(record, spec["date_fields"])
        if date_problem:
            result.rejected.append({"index": index, "reason": date_problem})
            continue
        key = tuple(record.get(k) for k in spec["key"])
        if key in seen:
            result.duplicates += 1
            continue
        seen.add(key)
        result.records.append(record)
    return result


def load_feeds(payloads: dict[str, Any]) -> dict[str, FeedResult]:
    """Load every known feed from ``payloads`` (missing feeds become unavailable)."""
    return {name: load_feed(name, payloads.get(name)) for name in FEED_NAMES}
