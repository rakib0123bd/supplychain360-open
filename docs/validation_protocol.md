# Validation protocol

**Status of this document:** the acceptance criteria below were written and committed to
`src/supplychain360/validation.py` (`ACCEPTANCE`) on 2026-12-12, *before* the validation harness was run for
the first time. They are not to be edited to fit results. If a criterion turns out to be badly chosen, it is
changed in a new protocol version with the reason recorded in `CHANGELOG.md`, and the old result stays in the
history.

## 1. What is being validated

SupplyChain360 does not predict anything by itself. It combines signals computed upstream (port risk,
container free time, ERP/TMS reconciliation exceptions, material stockout risk) with shipment records and
classifies exceptions with fixed rules. The questions that matter are therefore:

1. Are the rules implemented correctly?
2. How much does detection degrade when the upstream feeds are incomplete, stale, duplicated or malformed?
3. Does the pipeline keep running, and say so honestly, when a feed is broken?
4. Is it fast enough to be used interactively?
5. Can real logistics staff use it? (Not answerable by code.)

## 2. Data

All validation data is **synthetic**, produced by the seeded generator in `supplychain360.demo_data`.
No real shipment, carrier, company or tariff data is used.

Ground truth is written by the generator directly from the latent variables it samples
(`demo_data._truth_for`). That labelling code is separate from the classifier (`classify.py`). The clean-feed
run is therefore a cross-check between two independent implementations of the same written rules, not a
measurement of real-world accuracy.

Feed defects are injected per record with a single probability *p* applied independently to each defect type:

| Defect | Meaning |
|---|---|
| drop | a record is missing from a signal feed |
| stale ETA | an active shipment's current ETA was never updated (still equals planned ETA) |
| noise | a container's free-time clock is off by one day |
| malformed | a record is structurally invalid |
| duplicate | a record appears twice |

## 3. Procedure

Run `python scripts/build_validation_report.py`. It calls `supplychain360.validation.run_validation()`, which:

1. **Detection accuracy** - for each defect rate *p* in {0, 0.02, 0.05, 0.10, 0.20}: generate 20 worlds
   (seeds 1-20, 300 shipments each), inject defects, run the pipeline, and compare predicted
   `(shipment, exception type)` pairs against ground truth. Counts are pooled over the 20 worlds.
   Precision, recall and F1 are reported overall and per exception type.
2. **False-alert rate** - false-positive pairs per 100 evaluated shipments.
3. **Severity agreement** - among true-positive pairs, the share whose severity equals the ground-truth
   severity.
4. **Alert latency** - wall-clock time of the full pipeline (feed validation, classification, KPIs) on one
   1,000-shipment world with 5% defects, 15 repeats, median reported. This is processing latency on the
   machine that runs the script. It is hardware dependent and is not a production benchmark; it does not
   include the time upstream systems take to publish their feeds.
5. **Integration reliability** - 200 runs in which feeds are corrupted at record level (15% per defect type)
   and at top level (feed missing, wrong schema identifier, wrong shape, null). A run *completes* if the
   pipeline returns a usable snapshot without an unhandled error. A feed is *misreported* if its
   `available` flag in the feed status disagrees with whether it was actually usable.
6. **Independent user testing** - see section 5.

## 4. Predefined acceptance criteria

| ID | Criterion | Threshold |
|---|---|---|
| A1 | Clean feeds (p = 0): overall precision and recall | both = 1.00 |
| A2 | p = 0.05: overall precision | >= 0.90 |
| A2 | p = 0.05: overall recall | >= 0.85 |
| A3 | p = 0.05: false alerts per 100 shipments | <= 5.0 |
| A4 | Reliability: completion rate over 200 corrupted runs | = 1.00 |
| A4 | Reliability: broken feeds misreported | = 0 |
| A5 | Median latency, 1,000 shipments | <= 500 ms |
| A6 | p = 0.05: severity agreement on true positives | >= 0.95 |

Rationale: A1 must be exact because both sides implement the same deterministic rules; any difference is a
bug. A2 allows recall to fall with missing data (a dropped record cannot be detected by any rule) while
requiring that defects rarely create false alarms. The 0.10 and 0.20 runs are reported for information and
have no threshold.

Results, including any failed criterion, are published unedited in `reports/validation_report.pdf` and
`reports/validation_metrics.json`.

## 5. Independent user testing (not yet performed)

Planned procedure, to be carried out with people who did not develop the software:

- Participants: logistics, purchasing or materials staff at manufacturers; at least 5.
- Tasks: (1) find the three most urgent exceptions, (2) state the recommended action for one of them,
  (3) find the event history of a given shipment, (4) download a protocol, (5) say whether any feed is down.
- Measures: task completion, time on task, errors, System Usability Scale questionnaire, free comments.
- Records: one dated file per session under `docs/reviews/`, with the participant's consent and role
  (names only with written permission).

Until such sessions take place, the report states: **independent user testing - not yet performed**.

## 6. What this protocol does not establish

- Real-world detection performance. That depends on the quality of real upstream feeds and on the
  performance of the upstream models, which are validated in their own repositories.
- Business impact (cost avoided, downtime avoided).
- Behaviour on PostgreSQL or inside Docker in a given deployment (see `docs/limitations.md`).
