# Exception-management protocol: ERP / TMS data mismatch

**Exception type:** `DATA_MISMATCH`  
**Owner:** ERP data steward or purchasing

## Trigger

The reconciliation feed reports a missing, duplicate or inconsistent record linked to the shipment or its purchase order.

## Response time by severity

| Severity | First response |
|---|---|
| low | within 5 business days |
| medium | within 2 business days |
| high | next business day |

## Corrective actions

### Low (in addition to lower tiers)

1. Correct the record at its source system during the regular data-quality review.

### Medium (in addition to lower tiers)

1. Compare the purchase order, the shipment record and the goods receipt side by side.
2. Correct the wrong record in its source system (never only in the report).
3. Re-run reconciliation and confirm the exception clears.

### High (in addition to lower tiers)

1. Hold payment of the related freight and supplier invoices until quantities are confirmed.
2. Physically verify received quantity if the mismatch involves a goods receipt.
3. Record the root cause (keying error, interface failure, supplier short-ship) for the monthly review.

## Evidence to record

- Before/after values of the corrected record
- Root cause category

## Closure criteria

The reconciliation run no longer reports the exception.

---

Generic template from the SupplyChain360 open-source project (MIT License). Adapt roles, time limits and steps to your own contracts and organization. This document is operational guidance, not legal advice.
