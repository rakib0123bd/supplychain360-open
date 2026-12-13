# API walkthrough (synthetic demo)

Start the API:

```bash
python -m supplychain360 serve --port 8000
```

Load the synthetic demo world and read the KPIs:

```bash
curl -X POST http://127.0.0.1:8000/ingest/demo
curl http://127.0.0.1:8000/kpis
```

List critical open exceptions, then act on one (replace the identifier with one from the list):

```bash
curl "http://127.0.0.1:8000/exceptions?severity=critical"
curl -X POST http://127.0.0.1:8000/exceptions/X-0123456789/acknowledge \
     -H "Content-Type: application/json" -d '{"actor": "j.doe", "note": "drayage booked for tomorrow"}'
curl -X POST http://127.0.0.1:8000/exceptions/X-0123456789/resolve \
     -H "Content-Type: application/json" -d '{"actor": "j.doe", "note": "container returned"}'
```

Read a shipment's history and verify that the event log has not been altered:

```bash
curl http://127.0.0.1:8000/shipments/SHP-000001/events
curl http://127.0.0.1:8000/audit/verify
```

Download a protocol and the KPI report:

```bash
curl -OJ http://127.0.0.1:8000/protocols/DND_EXPOSURE
curl http://127.0.0.1:8000/kpis/report
```

Send your own feeds:

```bash
curl -X POST http://127.0.0.1:8000/ingest -H "Content-Type: application/json" -d '{
  "as_of": "2026-12-12",
  "actor": "nightly-job",
  "feeds": {
    "shipments": {
      "schema": "supplychain360.shipments/v1",
      "shipments": [{
        "shipment_id": "SHP-000123", "po_number": "PO-10001", "port_code": "USLAX", "stage": "in_transit",
        "planned_eta": "2026-12-20", "current_eta": "2026-12-27", "planned_delivery": "2026-12-24"
      }]
    }
  }
}'
```
