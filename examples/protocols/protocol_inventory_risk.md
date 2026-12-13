# Exception-management protocol: Inventory at risk

**Exception type:** `INVENTORY_RISK`  
**Owner:** Materials planner

## Trigger

An active shipment carries a material whose stockout risk level is high or critical in the material-risk feed.

## Response time by severity

| Severity | First response |
|---|---|
| high | next business day |
| critical | same business day |

## Corrective actions

### High (in addition to lower tiers)

1. Confirm on-hand quantity with a cycle count of the affected material.
2. Flag the shipment for priority handling: customs, drayage and receiving.
3. Check open orders and other inbound shipments of the same material that could be pulled in.

### Critical (in addition to lower tiers)

1. Agree a production sequence with planning that conserves the constrained material.
2. Request expedite or split-shipment quotes and compare them with the cost of line downtime.
3. Contact alternate or domestic suppliers for a bridging quantity.

## Evidence to record

- Cycle count result
- Options considered with cost and days recovered
- Decision and approver

## Closure criteria

Material received, or projected days of cover back above the safety-stock threshold.

---

Generic template from the SupplyChain360 open-source project (MIT License). Adapt roles, time limits and steps to your own contracts and organization. This document is operational guidance, not legal advice.
