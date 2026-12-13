from __future__ import annotations

from datetime import date

import pytest

AS_OF = date(2026, 12, 12)


def shipment(sid="SHP-000001", **overrides):
    base = {
        "shipment_id": sid, "po_number": "PO-10001", "container_id": "DEMU1234567", "carrier": "Carrier A (illustrative)",
        "origin": "CNSHA", "port_code": "USLAX", "destination": "Plant 1", "skus": ["SKU-0001"],
        "stage": "in_transit", "planned_eta": "2026-12-20", "current_eta": "2026-12-20",
        "planned_delivery": "2026-12-24", "delivered_date": None,
    }
    base.update(overrides)
    return base


def feeds(shipments, ports=(), containers=(), recon=(), materials=()):
    return {
        "shipments": {"schema": "supplychain360.shipments/v1", "data_label": "synthetic", "shipments": list(shipments)},
        "port_risk": {"schema": "portwatch.port_risk/v1", "data_label": "synthetic", "ports": list(ports)},
        "container_risk": {"schema": "freightcostguard.container_risk/v1", "data_label": "synthetic", "containers": list(containers)},
        "reconciliation": {"schema": "erptmsbridge.reconciliation/v1", "data_label": "synthetic", "exceptions": list(recon)},
        "material_risk": {"schema": "inventoryshield.material_risk/v1", "data_label": "synthetic", "materials": list(materials)},
    }


def port(code="USLAX", level="high", period="2026-12", score=0.7):
    return {"port_code": code, "port_name": code, "period": period, "risk_score": score, "risk_level": level,
            "alert": level in ("high", "critical"), "drivers": ["test driver"]}


def container(sid="SHP-000001", days=1, level="high", charge_type="demurrage", cid="DEMU1234567", projected=350.0, accrued=0.0):
    return {"container_id": cid, "shipment_id": sid, "carrier": "Carrier A (illustrative)", "port_code": "USLAX",
            "charge_type": charge_type, "free_time_expires": "2026-12-13", "days_remaining": days, "risk_level": level,
            "accrued_charge_usd": accrued, "projected_charge_usd": projected}


def material(sku="SKU-0001", level="high", shipments=("SHP-000001",), pos=()):
    return {"sku": sku, "description": "test part", "on_hand": 10.0, "safety_stock": 50.0, "days_of_cover": 4.0,
            "projected_stockout_date": "2026-12-16", "stockout_probability": 0.6, "risk_level": level,
            "affected_po_numbers": list(pos), "affected_shipment_ids": list(shipments), "production_lines_at_risk": ["LINE-A"]}


def recon(xid="EXC-000001", sid="SHP-000001", po="PO-10001", severity="medium", type_="quantity_mismatch"):
    return {"exception_id": xid, "type": type_, "severity": severity, "po_number": po, "shipment_id": sid,
            "sku": "SKU-0001", "detail": "ordered 100, received 90"}


@pytest.fixture
def as_of():
    return AS_OF
