# Methodology

## 1. Design principles

1. **Combine, do not re-predict.** Port risk, free-time clocks, reconciliation exceptions and stockout risk are
   computed by upstream systems. The control tower joins them to shipments and applies fixed, readable rules.
   There is no learned model in this repository.
2. **Every alert is explainable in one sentence** that names the field and threshold that triggered it.
3. **Fail visibly.** When a feed is missing or broken the dashboard says so. A silent gap would look like
   "no exceptions", which is the most dangerous output a monitoring tool can produce.
4. **History cannot be quietly rewritten.** Workflow actions and system detections go into an append-only,
   hash-chained log.

## 2. Pipeline

```
feed files ──> load & validate ──> index signals ──> classify each shipment ──> KPIs
 (JSON)        (quarantine bad      (by port, shipment,   (six rules)             │
                records)             PO, container)                               ▼
                                                              persist exceptions, snapshot, events
```

`supplychain360.tower.analyze()` is the pure pipeline (no database). `ControlTower.ingest()` adds persistence,
exception lifecycle and the event history.

### 2.1 Feed validation (`feeds.py`)

Each feed has a schema identifier and a JSON Schema for its records.

- Wrong top-level type, wrong schema identifier, or a record list that is not a list: the whole feed is marked
  **unavailable** with a reason.
- A record that fails its schema or contains an impossible calendar date: **rejected** (quarantined, counted,
  reason kept); the other records are used.
- Repeated primary key (for example the same container and charge type twice): later copies are dropped and
  counted as duplicates.
- The `shipments` feed is mandatory. Without it the ingest fails cleanly and the failure is logged.

### 2.2 Signal index (`classify.SignalIndex`)

- **Port risk** - one record per port: the latest period not after the as-of month; if only future periods
  exist, the earliest of them.
- **Container risk** - by `shipment_id`; if none, by `container_id` but only using records that carry no
  shipment id (container numbers are reused across voyages).
- **Reconciliation** - by `shipment_id`, or by `po_number` when the record has no shipment id.
- **Material risk** - through `affected_shipment_ids` and `affected_po_numbers`.

## 3. Exception rules (`classify.py`)

Severity scale: `low < medium < high < critical`. Upstream `moderate` maps to `medium`.
*Active* means the shipment's stage is not `delivered`.

| Type | Raised when | Severity |
|---|---|---|
| `FREIGHT_DELAY` | Active shipment; ETA slip >= 2 days (default). Slip = current ETA - planned ETA. An in-transit shipment whose ETA is already in the past is also treated as late by the days since its planned ETA. | 2-4 days medium; 5-9 high; >= 10 critical |
| `PORT_CONGESTION` | Stage is `in_transit` or `at_port`, and the discharge port's risk level is high or critical | the port's level |
| `DND_EXPOSURE` | Active shipment with a container clock at level high or critical | the worst clock's level |
| `DATA_MISMATCH` | A reconciliation exception is linked to the shipment or its PO (any stage, one exception each) | the upstream severity |
| `INVENTORY_RISK` | Active shipment linked to a material at risk level high or critical | the worst material's level |
| `PRODUCTION_DISRUPTION` | `INVENTORY_RISK` together with `FREIGHT_DELAY` or `PORT_CONGESTION` on the same shipment | always critical |

Delay thresholds and the on-time tolerance are fields of `classify.Rules` and can be changed per deployment.
Which upstream *levels* raise an exception (high and critical) is fixed in this version.

Why moderate signals raise nothing: this is a design choice to keep the exception queue short enough to work
through, made before any data was looked at. It has not been tuned or tested with users. Moderate records
remain visible in the "Upstream signals" tab and moderate container clocks still count toward D&D exposure.

### 3.1 Shipment status

| Status | Rule |
|---|---|
| delivered | stage is `delivered` |
| delayed | has a `FREIGHT_DELAY` exception |
| at_risk | not delayed, and has any exception of severity medium or above |
| on_schedule | otherwise |

### 3.2 Recommendations and protocols (`protocols.py`)

Each exception type has a protocol: trigger, owner, response time by severity, tiered corrective actions,
evidence to record and closure criteria. The recommendation shown for an exception is the list of actions for
its severity tier plus all lower tiers. The protocols are generic operating procedures written for this
project. They have not been reviewed by practitioners yet and are not legal advice.

## 4. KPIs (`kpi.py`)

| KPI | Definition |
|---|---|
| Active shipments | shipments with stage other than `delivered` |
| On-time delivery % | delivered shipments with delivered date <= planned delivery + 1 day (default tolerance), divided by delivered shipments. `n/a` when none delivered. |
| High-risk shipments | active shipments whose worst exception is high or critical |
| Potential D&D exposure | sum of `projected_charge_usd` over all container clocks of active shipments (every level; each container and charge type counted once). The projection itself is defined by the upstream feed. |
| Status counts | active shipments by status |

Each successful ingest stores a KPI snapshot, which gives a KPI history.

## 5. Exception lifecycle and event history (`tower.py`)

- Exception identifier = hash of (shipment, type, upstream key). The same problem keeps the same identifier
  across ingests, so its history stays together.
- States: `open` -> `acknowledged` -> `resolved` by a person; `cleared` by the system when an exception is no
  longer detected. A resolved or cleared exception that is detected again is reopened.
- Re-ingesting identical feeds changes nothing except one `FEEDS_INGESTED` event (idempotent).
- Events: `FEEDS_INGESTED`, `EXCEPTION_OPENED`, `EXCEPTION_REOPENED`, `EXCEPTION_SEVERITY_CHANGED`,
  `EXCEPTION_CLEARED`, `EXCEPTION_ACKNOWLEDGED`, `EXCEPTION_RESOLVED`.
- Each event stores `hash = SHA-256(previous hash + canonical JSON of its own content)`. `verify_chain()`
  recomputes the chain and returns the first sequence number that does not match. This detects edits, deletions
  and reordering of stored events. It does not prevent them and does not protect against someone who can
  rewrite the entire table; for that, export the latest hash to a system the database administrator does not
  control.

## 6. Synthetic demo world (`demo_data.py`)

A seeded generator produces shipments, ten ports, containers with free-time clocks, reconciliation exceptions
and forty materials. Parameters were chosen so that every rule fires often; they are not calibrated to real
frequencies. The default demo seed (9) was selected from seeds 1-30 only because its world contains all six
exception types; seed choice does not affect the validation, which uses seeds 1-20 and separate seeds for
latency and reliability.

Ground-truth labels are written by `_truth_for()` from the latent variables, separately from `classify.py`.
Per-diem amounts ($175 demurrage, $125 detention) are illustrative round numbers and are not any carrier's
tariff.
