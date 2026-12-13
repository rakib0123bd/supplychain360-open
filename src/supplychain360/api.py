"""REST API for the control tower (FastAPI).

Run with ``uvicorn supplychain360.api:create_app --factory`` or ``python -m supplychain360 serve``.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from . import __version__
from .classify import EXCEPTION_TYPES
from .demo_data import DEMO_AS_OF, DEMO_SEED, generate_world
from .kpi import kpi_report_markdown
from .protocols import PROTOCOLS, protocol_markdown
from .tower import ControlTower, make_engine


class IngestRequest(BaseModel):
    as_of: date
    feeds: dict[str, Any] = Field(description="Feed name -> feed payload. 'shipments' is required; the rest are optional.")
    actor: str = "api"


class WorkflowRequest(BaseModel):
    actor: str = Field(min_length=1)
    note: str = ""


def create_app(database_url: str | None = None) -> FastAPI:
    tower = ControlTower(make_engine(database_url))
    app = FastAPI(
        title="SupplyChain360 Control Tower API",
        version=__version__,
        description="Integrated freight visibility and exception management. Open source, MIT License.",
    )
    app.state.tower = tower

    def _summary(snap) -> dict[str, Any]:
        return {"ok": snap.ok, "error": snap.error, "as_of": snap.as_of.isoformat(), "data_label": snap.data_label,
                "kpis": snap.kpis, "feed_status": snap.feed_status,
                "exceptions_opened": snap.opened, "exceptions_changed": snap.changed, "exceptions_cleared": snap.cleared}

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    @app.post("/ingest")
    def ingest(request: IngestRequest) -> dict[str, Any]:
        snap = tower.ingest(request.feeds, request.as_of, actor=request.actor)
        if not snap.ok:
            raise HTTPException(status_code=422, detail=_summary(snap))
        return _summary(snap)

    @app.post("/ingest/demo")
    def ingest_demo(seed: int = DEMO_SEED, n_shipments: int = Query(300, ge=1, le=5000)) -> dict[str, Any]:
        """Load the seeded SYNTHETIC demo world."""
        world = generate_world(seed=seed, n_shipments=n_shipments, as_of=DEMO_AS_OF)
        return _summary(tower.ingest(world.feeds, world.as_of, actor="demo-loader"))

    @app.get("/kpis")
    def kpis() -> dict[str, Any]:
        latest = tower.latest_snapshot()
        if latest is None:
            raise HTTPException(status_code=404, detail="nothing ingested yet")
        return latest

    @app.get("/kpis/history")
    def kpi_history() -> list[dict[str, Any]]:
        return tower.kpi_history()

    @app.get("/kpis/report", response_class=PlainTextResponse)
    def kpi_report() -> str:
        latest = tower.latest_snapshot()
        if latest is None:
            raise HTTPException(status_code=404, detail="nothing ingested yet")
        return kpi_report_markdown(latest["kpis"], latest["feed_status"])

    @app.get("/shipments")
    def shipments(status: str | None = None) -> list[dict[str, Any]]:
        return tower.list_shipments(status=status)

    @app.get("/shipments/{shipment_id}")
    def shipment(shipment_id: str) -> dict[str, Any]:
        try:
            record = tower.get_shipment(shipment_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="shipment not found") from None
        record["exceptions"] = tower.list_exceptions(shipment_id=shipment_id)
        return record

    @app.get("/shipments/{shipment_id}/events")
    def shipment_events(shipment_id: str) -> list[dict[str, Any]]:
        return tower.events(shipment_id=shipment_id)

    @app.get("/exceptions")
    def exceptions(status: str | None = "open", type: str | None = None, severity: str | None = None) -> list[dict[str, Any]]:
        return tower.list_exceptions(status=status, type_=type, severity=severity)

    def _workflow(action, exception_id: str, request: WorkflowRequest) -> dict[str, Any]:
        try:
            return action(exception_id, request.actor, request.note)
        except KeyError:
            raise HTTPException(status_code=404, detail="exception not found") from None
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    @app.post("/exceptions/{exception_id}/acknowledge")
    def acknowledge(exception_id: str, request: WorkflowRequest) -> dict[str, Any]:
        return _workflow(tower.acknowledge, exception_id, request)

    @app.post("/exceptions/{exception_id}/resolve")
    def resolve(exception_id: str, request: WorkflowRequest) -> dict[str, Any]:
        return _workflow(tower.resolve, exception_id, request)

    @app.get("/events")
    def events(limit: int = Query(200, ge=1, le=5000)) -> list[dict[str, Any]]:
        return tower.events(limit=limit)

    @app.get("/audit/verify")
    def audit_verify() -> dict[str, Any]:
        return tower.verify_chain()

    @app.get("/protocols")
    def protocols() -> list[dict[str, str]]:
        return [{"type": t, "title": PROTOCOLS[t]["title"], "url": f"/protocols/{t}"} for t in EXCEPTION_TYPES]

    @app.get("/protocols/{exception_type}", response_class=PlainTextResponse)
    def protocol(exception_type: str) -> PlainTextResponse:
        if exception_type not in PROTOCOLS:
            raise HTTPException(status_code=404, detail="unknown exception type")
        return PlainTextResponse(
            protocol_markdown(exception_type), media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="protocol_{exception_type.lower()}.md"'},
        )

    return app

