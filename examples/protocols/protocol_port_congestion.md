# Exception-management protocol: Port congestion risk

**Exception type:** `PORT_CONGESTION`  
**Owner:** Logistics coordinator

## Trigger

A shipment still in transit to, or sitting at, a port whose congestion risk level is high or critical in the port-risk feed.

## Response time by severity

| Severity | First response |
|---|---|
| high | next business day |
| critical | same business day |

## Corrective actions

### High (in addition to lower tiers)

1. Pre-file customs entry and confirm documents are complete so the container can move on first availability.
2. Pre-book the drayage carrier and confirm chassis availability.
3. Add buffer days to the expected receipt date for shipments not yet arrived.

### Critical (in addition to lower tiers)

1. Ask the forwarder about discharge at an alternate port or inland routing for bookings not yet sailed.
2. Ask the terminal/carrier about extended gate hours or priority pickup programs.
3. Brief purchasing so that new orders are routed away from the affected gateway where practical.

## Evidence to record

- Port-risk record (period, score, drivers)
- Routing alternatives considered and their cost

## Closure criteria

Container gated out of the port, or the port's risk level returns to moderate or low.

---

Generic template from the SupplyChain360 open-source project (MIT License). Adapt roles, time limits and steps to your own contracts and organization. This document is operational guidance, not legal advice.
