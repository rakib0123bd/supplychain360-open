# Implementation guide

## 1. Install

```bash
pip install -e ".[dev]"            # SQLite only
pip install -e ".[dev,postgres]"   # adds the PostgreSQL driver
```

Python 3.11 or 3.12. Developed and tested on Python 3.12 / Windows 11; the CI workflow targets Ubuntu.

## 2. Provide the feeds

Put up to five JSON files in one directory. File name = feed name.

| File | `schema` value | Record list key | Mandatory | Typical producer |
|---|---|---|---|---|
| `shipments.json` | `supplychain360.shipments/v1` | `shipments` | yes | your TMS, or ERP-TMS Bridge |
| `port_risk.json` | `portwatch.port_risk/v1` | `ports` | no | PortWatch: `python -m portwatch.export --out port_risk.json` |
| `container_risk.json` | `freightcostguard.container_risk/v1` | `containers` | no | FreightCostGuard: `python -m freightcostguard.export --out container_risk.json` |
| `reconciliation.json` | `erptmsbridge.reconciliation/v1` | `exceptions` | no | ERP-TMS Bridge: `python -m erptmsbridge.export --out reconciliation.json` |
| `material_risk.json` | `inventoryshield.material_risk/v1` | `materials` | no | InventoryShield: `python -m inventoryshield.export --out material_risk.json` |

Every file has the same envelope:

```json
{
  "schema": "supplychain360.shipments/v1",
  "generated_at": "2026-12-12T06:00:00+00:00",
  "data_label": "synthetic",
  "shipments": [ { "...": "..." } ]
}
```

`data_label` is free text shown on the dashboard. Use `"synthetic"` for made-up data; the dashboard then shows
a prominent banner. Field-by-field definitions are in [`../data/data_dictionary.md`](../data/data_dictionary.md);
the authoritative JSON Schemas are in `src/supplychain360/feeds.py` (`FEED_SPECS`). Complete examples are in
`data/sample/`.

Minimal shipment record:

```json
{
  "shipment_id": "SHP-000123", "po_number": "PO-10001", "container_id": "DEMU1234567",
  "port_code": "USLAX", "stage": "in_transit",
  "planned_eta": "2026-12-20", "current_eta": "2026-12-23", "planned_delivery": "2026-12-24",
  "delivered_date": null, "skus": ["SKU-0001"]
}
```

Identifiers must match across feeds exactly (same `shipment_id`, `po_number`, `container_id`, `sku`,
UN/LOCODE `port_code`). Normalise them upstream.

## 3. Run

### Command line

```bash
python -m supplychain360 analyze --dir /path/to/feeds --as-of 2026-12-12          # Markdown KPI report
python -m supplychain360 analyze --dir /path/to/feeds --as-of 2026-12-12 --json
python -m supplychain360 analyze --dir /path/to/feeds --database-url sqlite:///tower.db   # also persist
python -m supplychain360 protocols --out ./protocols                               # write the six protocols
python -m supplychain360 demo --out ./demo-feeds                                   # synthetic feeds
```

Exit code 2 means the shipments feed could not be used.

### Dashboard

```bash
streamlit run app/streamlit_app.py
SC360_FEED_DIR=/path/to/feeds streamlit run app/streamlit_app.py
```

The dashboard holds its exception state in memory; see `limitations.md`.

### REST API

```bash
python -m supplychain360 serve --port 8000        # interactive docs at /docs
DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db python -m supplychain360 serve
```

Without `DATABASE_URL` the API uses `sqlite:///supplychain360.db` in the working directory.

| Method and path | Purpose |
|---|---|
| `GET /health` | liveness |
| `POST /ingest` | body `{"as_of": "YYYY-MM-DD", "feeds": {"shipments": {...}, "port_risk": {...}}, "actor": "name"}`; 422 if the shipments feed is unusable |
| `POST /ingest/demo` | load the synthetic demo |
| `GET /kpis`, `GET /kpis/history`, `GET /kpis/report` | latest KPIs, history, Markdown report |
| `GET /shipments?status=`, `GET /shipments/{id}`, `GET /shipments/{id}/events` | visibility and per-shipment history |
| `GET /exceptions?status=&type=&severity=` | exception queue (default `status=open`) |
| `POST /exceptions/{id}/acknowledge`, `POST /exceptions/{id}/resolve` | body `{"actor": "name", "note": "text"}`; 409 on an invalid transition |
| `GET /events?limit=` | latest events |
| `GET /audit/verify` | recompute the event hash chain |
| `GET /protocols`, `GET /protocols/{type}` | list and download protocols |

A worked example with `curl` is in [`../examples/api_walkthrough.md`](../examples/api_walkthrough.md).

**Security:** there is no authentication. Bind to localhost or put the API behind your own authenticated
reverse proxy.

### Python

```python
from datetime import date
from supplychain360.tower import analyze, ControlTower, make_engine

snapshot = analyze(feeds, date(2026, 12, 12))          # pure, no database
snapshot.kpis, snapshot.findings, snapshot.feed_status

tower = ControlTower(make_engine("sqlite:///tower.db"))
tower.ingest(feeds, date(2026, 12, 12), actor="nightly-job")
tower.list_exceptions(status="open", severity="critical")
tower.verify_chain()
```

## 4. Scheduling

Run the upstream exports, then one ingest, on a schedule (for example hourly during business hours). Ingest is
idempotent: identical feeds add only one `FEEDS_INGESTED` event.

## 5. Changing thresholds

```python
from supplychain360.classify import Rules
tower = ControlTower(engine, rules=Rules(delay_min_days=3, delay_high_days=7, on_time_tolerance_days=0))
```

## 6. Docker and PostgreSQL (untested)

`Dockerfile` and `docker-compose.yml` are provided. They were written without a Docker installation and have
**not** been built or run by the developers; treat them as a starting point and expect to debug them. The CI
workflow defines jobs that build the image and run `tests/test_postgres.py` against PostgreSQL 16.

```bash
docker compose up --build      # API on :8000, dashboard on :8501, PostgreSQL for the API
```

## 7. Adapting the protocols

`python -m supplychain360 protocols --out ./protocols` writes editable Markdown. Replace roles, response times
and steps with your own. To change what the software itself recommends, edit `PROTOCOLS` in
`src/supplychain360/protocols.py`.
