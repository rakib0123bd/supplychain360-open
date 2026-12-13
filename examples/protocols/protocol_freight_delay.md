# Exception-management protocol: Freight delay

**Exception type:** `FREIGHT_DELAY`  
**Owner:** Logistics coordinator

## Trigger

An active shipment's current ETA is at least the configured number of days (default 2) later than its planned ETA.

## Response time by severity

| Severity | First response |
|---|---|
| medium | next business day |
| high | same business day |
| critical | within 4 hours |

## Corrective actions

### Medium (in addition to lower tiers)

1. Confirm the revised ETA with the carrier or forwarder and record the stated cause.
2. Update the expected receipt date on the purchase order in the ERP.
3. Notify the purchasing contact and the receiving dock of the new date.

### High (in addition to lower tiers)

1. Check which materials are on the shipment and their current days of cover.
2. Ask the carrier for a recovery plan (priority discharge, transload, team drivers).
3. Re-book drayage and warehouse appointments to the new ETA to avoid no-show fees.

### Critical (in addition to lower tiers)

1. Escalate to the supply-chain manager and production planning.
2. Request quotes for partial expedite (air or expedited truck) of the constrained items only.
3. Review alternate sources or inter-plant transfers for the affected materials.

## Evidence to record

- Carrier's revised ETA and stated cause
- Date/time and name of each contact
- ERP date change reference

## Closure criteria

Shipment delivered, or ETA restored to within tolerance for two consecutive updates.

---

Generic template from the SupplyChain360 open-source project (MIT License). Adapt roles, time limits and steps to your own contracts and organization. This document is operational guidance, not legal advice.
