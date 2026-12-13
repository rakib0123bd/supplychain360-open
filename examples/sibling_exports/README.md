# Sibling example exports

Unmodified copies, taken on 2026-12-12, of the example export committed in each sibling repository:

| File | Copied from | Data label |
|---|---|---|
| `port_risk.json` | `portwatch-early-warning/examples/port_risk.json` | public (BTS port statistics; period 2023-09, retrospective) |
| `container_risk.json` | `freightcost-guard/examples/container_risk.json` | synthetic |
| `reconciliation.json` | `erp-tms-bridge/examples/reconciliation.json` | synthetic |
| `material_risk.json` | `inventory-shield/examples/material_risk.json` | synthetic |

`tests/test_sibling_exports.py` loads each file through the feed validators and requires that every
record is accepted. This shows that the file formats agree.

It does **not** show an end-to-end run: the four files come from four independently generated
datasets, so their shipment, purchase-order and material identifiers do not refer to the same
things, and joining them to one shipments feed would be meaningless. A joint run on one shared
dataset is on the roadmap.
