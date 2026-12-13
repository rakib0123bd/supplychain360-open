# SupplyChain360 - Integrated Freight Visibility and Exception Management Platform

[![tests](https://github.com/rakib0123bd/supplychain360-open/actions/workflows/tests.yml/badge.svg)](https://github.com/rakib0123bd/supplychain360-open/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

An open-source supply-chain **control tower** for small and mid-sized manufacturers. It combines four kinds of
signal into one prioritised exception queue, tells the user what to do about each exception, and keeps an
auditable history of what happened to every shipment.

> **Project status: early prototype (v0.1.0, 2026-12-12).** The software runs and is tested, but it has been
> exercised only on **synthetic data**. It has not been deployed at a company, has not been through independent
> user testing, and has no external technical review yet. See [Honest status](#honest-status).

SupplyChain360 is the integration layer of the *Open-Source Logistics Intelligence and Supply Chain Resilience
Framework for U.S. Manufacturers*:

| Project | Role | Feed consumed here |
|---|---|---|
| [PortWatch](https://github.com/rakib0123bd/portwatch-early-warning) | Port congestion and freight delay early warning | `port_risk.json` |
| [FreightCostGuard](https://github.com/rakib0123bd/freightcost-guard) | Detention and demurrage risk | `container_risk.json` |
| [ERP-TMS Bridge](https://github.com/rakib0123bd/erp-tms-bridge) | ERP / TMS integration and reconciliation | `reconciliation.json` |
| [InventoryShield](https://github.com/rakib0123bd/inventory-shield) | Inventory disruption and production risk | `material_risk.json` |
| **SupplyChain360** (this repository) | Control tower | all of the above + `shipments.json` |

The projects are loosely coupled: SupplyChain360 imports no code from the others. It reads the JSON files they
export, so any of them can be replaced by another system that writes the same format.

## The problem

Large shippers buy visibility platforms that pull carrier, port, ERP and inventory data into one screen.
Smaller manufacturers usually cannot justify the licence and integration cost, so the same information sits in
separate places: carrier portals, terminal websites, the ERP, a planner's spreadsheet. The consequences are
familiar: a container reaches its last free day unnoticed and starts accruing demurrage; a late vessel is
discovered when the line is already short of parts; a goods receipt that never matched its purchase order
surfaces at month end.

U.S. manufacturing is dominated by small firms, and their exposure to freight disruption is a recognised
national concern: port congestion in 2021-2022 led to the Ocean Shipping Reform Act of 2022 and to new Federal
Maritime Commission rules on detention and demurrage billing. A free, inspectable tool that a small logistics
team can run on a laptop lowers the cost of basic supply-chain visibility for the firms least able to buy it.

This project does not claim to have achieved that outcome. It provides working software and a documented
method so that the claim can be tested.

## What it does

- **Centralised shipment visibility** - one table of shipments with status *on schedule / at risk / delayed*.
- **Automated exception classification** - six transparent rules:
  `FREIGHT_DELAY`, `PORT_CONGESTION`, `DND_EXPOSURE`, `DATA_MISMATCH`, `INVENTORY_RISK`, and the compound
  `PRODUCTION_DISRUPTION` (a late or congestion-exposed shipment carrying a material close to stockout).
- **Corrective-action recommendations** for every exception, scaled to severity.
- **Downloadable exception-management protocols** - six Markdown procedures (trigger, owner, response time,
  steps, evidence, closure). See [`examples/protocols/`](examples/protocols/).
- **Management KPIs** - active shipments, on-time delivery, high-risk shipments, potential D&D exposure, plus a
  Markdown KPI report and KPI history.
- **Exception workflow** - open, acknowledge, resolve; exceptions clear themselves when no longer detected and
  reopen if they come back.
- **Auditable shipment event history** - append-only and hash-chained, with a verification call that detects
  any edited or deleted event.
- **Degraded-mode operation** - a missing or malformed feed is reported on screen; bad records are quarantined;
  the rest keeps working.
- **Three interfaces** - Streamlit dashboard, REST API (FastAPI), command line.

## Quick start

Requires Python 3.11 or 3.12.

```bash
git clone https://github.com/rakib0123bd/supplychain360-open.git
cd supplychain360-open
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

pytest                                                  # run the test suite
streamlit run app/streamlit_app.py                      # dashboard on the synthetic demo
python -m supplychain360 serve                          # REST API on http://127.0.0.1:8000/docs
python -m supplychain360 analyze --dir data/sample      # KPI report in the terminal
python scripts/build_validation_report.py               # re-run validation, regenerate the report
```

Using your own data: write the five feed files described in
[`docs/implementation_guide.md`](docs/implementation_guide.md) into a directory and point the dashboard
(sidebar, or `SC360_FEED_DIR`) or `analyze --dir` at it. Only `shipments.json` is mandatory.

## Synthetic demo output

![Dashboard overview showing the synthetic demo world](docs/screenshots/2026-12-12_control_tower_overview.png)

*Dashboard on the synthetic demo world. Every number in the image is fictional.*

`python -m supplychain360 analyze --dir data/sample` prints, for the committed synthetic sample (seed 9,
300 shipments, as of 2026-12-12):

| KPI | Value |
|---|---|
| Active shipments | 195 |
| On-time delivery (delivered shipments) | 80.0% |
| High-risk shipments | 107 |
| Potential D&D exposure | $34,025.00 |
| On schedule / at risk / delayed | 76 / 79 / 40 |

These are properties of a made-up world that is deliberately dense in exceptions so that every rule is
exercised. They are not benchmarks and say nothing about any real operation.

## Validation results

Procedure and acceptance criteria were fixed in [`docs/validation_protocol.md`](docs/validation_protocol.md)
before the first run. Full results: [`reports/validation_report.pdf`](reports/validation_report.pdf) and
[`reports/validation_metrics.json`](reports/validation_metrics.json), both generated by
`scripts/build_validation_report.py`. Summary of the run of 2026-12-12 (synthetic data, 20 seeded worlds of
300 shipments per defect rate):

| Injected feed defect rate | Precision | Recall | False alerts per 100 shipments |
|---|---|---|---|
| 0% (clean feeds) | 1.000 | 1.000 | 0.00 |
| 2% | 1.000 | 0.961 | 0.02 |
| 5% | 1.000 | 0.912 | 0.00 |
| 10% | 0.998 | 0.847 | 0.13 |
| 20% | 0.998 | 0.684 | 0.13 |

- Integration reliability: 200 of 200 runs with heavily corrupted feeds completed without an unhandled error;
  every broken feed was reported as unavailable.
- Alert latency: a few hundred milliseconds for 1,000 shipments on the development laptop (exact figures in the
  report; hardware dependent, not a production benchmark).
- All nine automated acceptance criteria passed.
- **Independent user testing: not yet performed.**

How to read this: the clean-feed row confirms that the classifier and an independently written labelling
routine agree on the rules. The other rows show that detection is only as good as the feeds: at 20% defects
about a third of true exceptions are missed, because a rule cannot fire on a record that never arrived.
None of this measures performance in a real supply chain.

## Honest status

| Item | Status |
|---|---|
| Source code, tests, CI workflow | Available. 54 tests pass locally on Python 3.12 / Windows 11 (1 PostgreSQL test skipped). First GitHub Actions run (2026-12-13 (UTC)): all four jobs passed (SQLite on Python 3.11 and 3.12, PostgreSQL, Docker build). |
| Data | Synthetic only. No real company, carrier or tariff data. |
| Validation | On synthetic data only, as described above. |
| PostgreSQL | Supported through SQLAlchemy. Not exercised in the development environment; the CI job that runs `tests/test_postgres.py` (one end-to-end test) against PostgreSQL 16 passed on its first run (2026-12-13 (UTC)). |
| Docker | The CI job that builds the image passed on its first run (2026-12-13 (UTC)). The image has **not been run**, and `docker-compose.yml` has not been exercised anywhere. |
| Integration with sibling projects | Feed formats agreed and each sibling's committed example export is loaded in tests (`examples/sibling_exports/`). No joint run on one shared dataset yet. |
| Independent user testing | Not yet performed. |
| Independent technical review | None yet. See [`docs/reviews/`](docs/reviews/). |
| Screenshots / demo video | One dashboard screenshot of the synthetic demo in [`docs/screenshots/`](docs/screenshots/). No demo video yet. |
| Releases / DOI | v0.1.0 is tagged and published as a GitHub release (December 2026). It is not archived and has no DOI yet. |
| Production deployments | None known. |

## Documentation

- [`docs/methodology.md`](docs/methodology.md) - rules, thresholds, KPI definitions, event history design
- [`docs/validation_protocol.md`](docs/validation_protocol.md) - what is measured and the acceptance criteria
- [`docs/limitations.md`](docs/limitations.md) - what the software does not do and has not shown
- [`docs/implementation_guide.md`](docs/implementation_guide.md) - feed formats, API, deployment
- [`data/data_dictionary.md`](data/data_dictionary.md) - every field of every feed

## Repository layout

```
src/supplychain360/   feeds.py  classify.py  kpi.py  protocols.py  tower.py  api.py  demo_data.py  validation.py
app/streamlit_app.py  dashboard
data/sample/          synthetic demo feeds + ground truth
examples/             protocols, API walkthrough, sibling example exports
scripts/              validation report builder
tests/                pytest suite
reports/              generated validation report
```

## Roadmap

1. Run the Docker image and `docker-compose.yml` end to end; widen the PostgreSQL tests beyond the single CI test.
2. Joint end-to-end run with the four sibling projects on one shared dataset.
3. Independent user testing with logistics staff; publish the session notes, including problems found.
4. Authentication and role separation for the API (currently none: run it on a trusted network only).
5. Carrier and terminal API adapters for the shipments feed.
6. Release archived with a DOI.

## License and citation

MIT License - see [`LICENSE`](LICENSE). To cite, see [`CITATION.cff`](CITATION.cff).

Decision support only. The software flags and recommends; people decide. Nothing in this repository is legal
advice.
