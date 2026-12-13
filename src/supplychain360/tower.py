"""The control tower service: ingest feeds, persist exceptions, keep an auditable event history.

Persistence uses SQLAlchemy Core so the same code runs on SQLite (default,
zero-configuration) and PostgreSQL (set ``DATABASE_URL``).

Event history is append-only and hash-chained: every event stores the SHA-256
of the previous event's hash plus its own canonical content, so any later
edit or deletion of a row is detectable with :meth:`ControlTower.verify_chain`.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

from .classify import Finding, Rules, SignalIndex, classify_all, max_severity, shipment_status
from .feeds import FeedResult, load_feeds
from .kpi import compute_kpis
from .protocols import recommend

GENESIS_HASH = "0" * 64
DEFAULT_DATABASE_URL = "sqlite:///supplychain360.db"

metadata = MetaData()

shipments_table = Table(
    "sc360_shipments", metadata,
    Column("shipment_id", String(64), primary_key=True),
    Column("status", String(16), nullable=False),
    Column("max_severity", String(16)),
    Column("payload", Text, nullable=False),
)

exceptions_table = Table(
    "sc360_exceptions", metadata,
    Column("exception_id", String(32), primary_key=True),
    Column("shipment_id", String(64), nullable=False, index=True),
    Column("type", String(32), nullable=False),
    Column("severity", String(16), nullable=False),
    Column("detail", Text, nullable=False),
    Column("source_feed", String(32), nullable=False),
    Column("recommendations", Text, nullable=False),
    Column("status", String(16), nullable=False),  # open | acknowledged | resolved | cleared
    Column("first_seen", String(40), nullable=False),
    Column("last_seen", String(40), nullable=False),
)

events_table = Table(
    "sc360_events", metadata,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("ts", String(40), nullable=False),
    Column("shipment_id", String(64), index=True),
    Column("event_type", String(40), nullable=False),
    Column("actor", String(80), nullable=False),
    Column("payload", Text, nullable=False),
    Column("prev_hash", String(64), nullable=False),
    Column("hash", String(64), nullable=False),
)

snapshots_table = Table(
    "sc360_snapshots", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("as_of", String(10), nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("kpis", Text, nullable=False),
    Column("feed_status", Text, nullable=False),
)


def make_engine(database_url: str | None = None) -> Engine:
    url = database_url or os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    if url in ("sqlite://", "sqlite:///:memory:"):
        # One shared in-memory database, usable from several threads (tests, Streamlit).
        return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url)


def exception_id(shipment_id: str, type_: str, key: str = "") -> str:
    """Stable identifier, so the same problem keeps its id (and its history) across ingests."""
    digest = hashlib.sha1(f"{shipment_id}|{type_}|{key}".encode()).hexdigest()[:10].upper()
    return f"X-{digest}"


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def event_hash(prev_hash: str, ts: str, shipment_id: str | None, event_type: str, actor: str, payload: str) -> str:
    body = _canonical({"ts": ts, "shipment_id": shipment_id, "event_type": event_type, "actor": actor, "payload": payload})
    return hashlib.sha256((prev_hash + body).encode()).hexdigest()


@dataclass
class Snapshot:
    """Result of one ingest."""

    ok: bool
    as_of: date
    shipments: list[dict[str, Any]] = field(default_factory=list)
    findings: dict[str, list[Finding]] = field(default_factory=dict)
    statuses: dict[str, str] = field(default_factory=dict)
    kpis: dict[str, Any] = field(default_factory=dict)
    feeds: dict[str, FeedResult] = field(default_factory=dict)
    error: str | None = None
    opened: int = 0
    changed: int = 0
    cleared: int = 0

    @property
    def feed_status(self) -> list[dict[str, Any]]:
        return [f.status() for f in self.feeds.values()]

    @property
    def data_label(self) -> str | None:
        labels = {f.data_label for f in self.feeds.values() if f.available and f.data_label}
        if not labels:
            return None
        return "synthetic" if labels == {"synthetic"} else "mixed: " + ", ".join(sorted(labels))


def analyze(payloads: dict[str, Any], as_of: date, rules: Rules = Rules()) -> Snapshot:
    """Pure, database-free pipeline: load feeds -> classify -> KPIs.

    The shipments feed is mandatory. Every other feed is optional; when one is
    unavailable its exception type is simply not raised and the feed is shown
    as unavailable in ``feed_status``.
    """
    feeds = load_feeds(payloads)
    snap = Snapshot(ok=False, as_of=as_of, feeds=feeds)
    if not feeds["shipments"].available:
        snap.error = f"shipments feed unavailable: {feeds['shipments'].error}"
        return snap
    index = SignalIndex(feeds, as_of)
    snap.shipments = feeds["shipments"].records
    snap.findings = classify_all(snap.shipments, index, rules)
    snap.statuses = {s["shipment_id"]: shipment_status(s, snap.findings[s["shipment_id"]]) for s in snap.shipments}
    snap.kpis = compute_kpis(snap.shipments, snap.findings, index, rules)
    snap.ok = True
    return snap


class ControlTower:
    """Stateful facade used by the API, the CLI and the dashboard."""

    def __init__(self, engine: Engine | None = None, rules: Rules = Rules()) -> None:
        self.engine = engine or make_engine()
        self.rules = rules
        metadata.create_all(self.engine)

    # ------------------------------------------------------------------ events
    def _append_event(self, conn, ts: str, shipment_id: str | None, event_type: str, actor: str, payload: dict[str, Any]) -> None:
        last = conn.execute(select(events_table.c.hash).order_by(events_table.c.seq.desc()).limit(1)).scalar()
        prev = last or GENESIS_HASH
        body = _canonical(payload)
        conn.execute(insert(events_table).values(
            ts=ts, shipment_id=shipment_id, event_type=event_type, actor=actor, payload=body,
            prev_hash=prev, hash=event_hash(prev, ts, shipment_id, event_type, actor, body),
        ))

    def events(self, shipment_id: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        query = select(events_table).order_by(events_table.c.seq)
        if shipment_id is not None:
            query = query.where(events_table.c.shipment_id == shipment_id)
        with self.engine.connect() as conn:
            rows = [dict(r._mapping) for r in conn.execute(query)]
        for row in rows:
            row["payload"] = json.loads(row["payload"])
        return rows[-limit:] if limit else rows

    def verify_chain(self) -> dict[str, Any]:
        """Recompute the hash chain. ``ok`` is False if any stored event was altered, removed or reordered."""
        prev = GENESIS_HASH
        count = 0
        with self.engine.connect() as conn:
            for row in conn.execute(select(events_table).order_by(events_table.c.seq)):
                r = row._mapping
                expected = event_hash(prev, r["ts"], r["shipment_id"], r["event_type"], r["actor"], r["payload"])
                if r["prev_hash"] != prev or r["hash"] != expected:
                    return {"ok": False, "events": count, "first_bad_seq": r["seq"]}
                prev = r["hash"]
                count += 1
        return {"ok": True, "events": count, "first_bad_seq": None}

    # ------------------------------------------------------------------ ingest
    def ingest(self, payloads: dict[str, Any], as_of: date, actor: str = "system", now: datetime | None = None) -> Snapshot:
        """Run the pipeline and persist its outcome. Never raises on bad feed content."""
        ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        snap = analyze(payloads, as_of, self.rules)
        with self.engine.begin() as conn:
            self._append_event(conn, ts, None, "FEEDS_INGESTED", actor, {"as_of": as_of.isoformat(), "ok": snap.ok, "feeds": snap.feed_status})
            if not snap.ok:
                return snap

            conn.execute(delete(shipments_table))
            if snap.shipments:
                conn.execute(insert(shipments_table), [
                    {"shipment_id": s["shipment_id"], "status": snap.statuses[s["shipment_id"]],
                     "max_severity": max_severity(snap.findings[s["shipment_id"]]), "payload": _canonical(s)}
                    for s in snap.shipments
                ])

            existing = {r._mapping["exception_id"]: dict(r._mapping) for r in conn.execute(select(exceptions_table))}
            detected: set[str] = set()
            for sid, findings in snap.findings.items():
                for f in findings:
                    xid = exception_id(sid, f.type, f.key)
                    detected.add(xid)
                    recs = json.dumps(recommend(f))
                    old = existing.get(xid)
                    if old is None or old["status"] in ("resolved", "cleared"):
                        values = dict(shipment_id=sid, type=f.type, severity=f.severity, detail=f.detail,
                                      source_feed=f.source_feed, recommendations=recs, status="open", last_seen=ts)
                        if old is None:
                            conn.execute(insert(exceptions_table).values(exception_id=xid, first_seen=ts, **values))
                            event = "EXCEPTION_OPENED"
                        else:
                            conn.execute(update(exceptions_table).where(exceptions_table.c.exception_id == xid).values(**values))
                            event = "EXCEPTION_REOPENED"
                        self._append_event(conn, ts, sid, event, actor,
                                           {"exception_id": xid, "type": f.type, "severity": f.severity, "detail": f.detail})
                        snap.opened += 1
                    else:
                        conn.execute(update(exceptions_table).where(exceptions_table.c.exception_id == xid).values(
                            severity=f.severity, detail=f.detail, recommendations=recs, last_seen=ts))
                        if old["severity"] != f.severity:
                            self._append_event(conn, ts, sid, "EXCEPTION_SEVERITY_CHANGED", actor,
                                               {"exception_id": xid, "type": f.type, "from": old["severity"], "to": f.severity})
                            snap.changed += 1

            for xid, old in existing.items():
                if xid not in detected and old["status"] in ("open", "acknowledged"):
                    conn.execute(update(exceptions_table).where(exceptions_table.c.exception_id == xid).values(status="cleared", last_seen=ts))
                    self._append_event(conn, ts, old["shipment_id"], "EXCEPTION_CLEARED", actor,
                                       {"exception_id": xid, "type": old["type"], "reason": "no longer detected"})
                    snap.cleared += 1

            conn.execute(insert(snapshots_table).values(
                as_of=as_of.isoformat(), created_at=ts, kpis=_canonical(snap.kpis), feed_status=_canonical(snap.feed_status)))
        return snap

    # --------------------------------------------------------------- workflow
    def _transition(self, xid: str, new_status: str, allowed_from: tuple[str, ...], event_type: str,
                    actor: str, note: str, now: datetime | None) -> dict[str, Any]:
        ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        with self.engine.begin() as conn:
            row = conn.execute(select(exceptions_table).where(exceptions_table.c.exception_id == xid)).first()
            if row is None:
                raise KeyError(xid)
            current = row._mapping["status"]
            if current not in allowed_from:
                raise ValueError(f"exception {xid} is '{current}'; cannot move to '{new_status}'")
            conn.execute(update(exceptions_table).where(exceptions_table.c.exception_id == xid).values(status=new_status))
            self._append_event(conn, ts, row._mapping["shipment_id"], event_type, actor,
                               {"exception_id": xid, "from": current, "to": new_status, "note": note})
        return self.get_exception(xid)

    def acknowledge(self, xid: str, actor: str, note: str = "", now: datetime | None = None) -> dict[str, Any]:
        return self._transition(xid, "acknowledged", ("open",), "EXCEPTION_ACKNOWLEDGED", actor, note, now)

    def resolve(self, xid: str, actor: str, note: str = "", now: datetime | None = None) -> dict[str, Any]:
        return self._transition(xid, "resolved", ("open", "acknowledged"), "EXCEPTION_RESOLVED", actor, note, now)

    # ------------------------------------------------------------------ reads
    @staticmethod
    def _exception_row(mapping) -> dict[str, Any]:
        row = dict(mapping)
        row["recommendations"] = json.loads(row["recommendations"])
        return row

    def get_exception(self, xid: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(select(exceptions_table).where(exceptions_table.c.exception_id == xid)).first()
        if row is None:
            raise KeyError(xid)
        return self._exception_row(row._mapping)

    def list_exceptions(self, status: str | None = None, type_: str | None = None, severity: str | None = None,
                        shipment_id: str | None = None) -> list[dict[str, Any]]:
        query = select(exceptions_table)
        if status:
            query = query.where(exceptions_table.c.status == status)
        if type_:
            query = query.where(exceptions_table.c.type == type_)
        if severity:
            query = query.where(exceptions_table.c.severity == severity)
        if shipment_id:
            query = query.where(exceptions_table.c.shipment_id == shipment_id)
        with self.engine.connect() as conn:
            rows = [self._exception_row(r._mapping) for r in conn.execute(query.order_by(exceptions_table.c.exception_id))]
        return rows

    def list_shipments(self, status: str | None = None) -> list[dict[str, Any]]:
        query = select(shipments_table).order_by(shipments_table.c.shipment_id)
        if status:
            query = query.where(shipments_table.c.status == status)
        with self.engine.connect() as conn:
            return [
                {**json.loads(r._mapping["payload"]), "status": r._mapping["status"], "max_severity": r._mapping["max_severity"]}
                for r in conn.execute(query)
            ]

    def get_shipment(self, shipment_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(select(shipments_table).where(shipments_table.c.shipment_id == shipment_id)).first()
        if row is None:
            raise KeyError(shipment_id)
        return {**json.loads(row._mapping["payload"]), "status": row._mapping["status"], "max_severity": row._mapping["max_severity"]}

    def latest_snapshot(self) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(snapshots_table).order_by(snapshots_table.c.id.desc()).limit(1)).first()
        if row is None:
            return None
        m = row._mapping
        return {"as_of": m["as_of"], "created_at": m["created_at"], "kpis": json.loads(m["kpis"]), "feed_status": json.loads(m["feed_status"])}

    def kpi_history(self) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(snapshots_table).order_by(snapshots_table.c.id)).all()
        return [{"as_of": r._mapping["as_of"], "created_at": r._mapping["created_at"], **json.loads(r._mapping["kpis"])} for r in rows]
