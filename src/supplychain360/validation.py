"""Validation harness (synthetic data only).

Measures what docs/validation_protocol.md defines:

* exception detection accuracy (precision / recall / F1 against ground truth),
* false-alert rate (false alerts per 100 evaluated shipments),
* alert latency (wall-clock pipeline processing time),
* integration reliability (pipeline survival and feed-status reporting under
  corrupted input).

Independent user testing is part of the protocol but cannot be produced by
code; it is reported as "not yet performed" until real sessions are recorded.
"""
from __future__ import annotations

import statistics
import time
from typing import Any

from .classify import EXCEPTION_TYPES
from .demo_data import DefectRates, corrupt_top_level, generate_world, inject_defects
from .feeds import SIGNAL_FEEDS
from .tower import analyze

# Predefined in docs/validation_protocol.md BEFORE the first validation run. Do not edit to fit results.
ACCEPTANCE = {
    "A1_clean_precision_min": 1.0,
    "A1_clean_recall_min": 1.0,
    "A2_defect_precision_min": 0.90,
    "A2_defect_recall_min": 0.85,
    "A3_false_alerts_per_100_max": 5.0,
    "A4_reliability_completion_min": 1.0,
    "A5_latency_median_ms_max": 500.0,
    "A6_severity_agreement_min": 0.95,
}
DEFAULT_DEFECT_RATE = 0.05
DEFECT_SWEEP = (0.0, 0.02, 0.05, 0.10, 0.20)


def _prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": None if precision is None else round(precision, 4),
            "recall": None if recall is None else round(recall, 4),
            "f1": None if f1 is None else round(f1, 4)}


def detection_accuracy(rate: float, seeds: range, n_shipments: int = 300) -> dict[str, Any]:
    """Pooled detection metrics over several seeded worlds at one defect rate."""
    counts = {t: [0, 0, 0] for t in EXCEPTION_TYPES}  # tp, fp, fn
    severity_match = severity_total = shipments = 0
    for seed in seeds:
        world = generate_world(seed=seed, n_shipments=n_shipments)
        feeds = inject_defects(world, DefectRates.uniform(rate), seed=seed + 10_000)
        snap = analyze(feeds, world.as_of)
        if not snap.ok:
            raise RuntimeError(f"pipeline failed on seed {seed}: {snap.error}")
        shipments += len(world.truth)
        for sid, truth in world.truth.items():
            predicted: dict[str, str] = {}
            for f in snap.findings.get(sid, []):
                predicted.setdefault(f.type, f.severity)
            for t in EXCEPTION_TYPES:
                if t in predicted and t in truth:
                    counts[t][0] += 1
                    severity_total += 1
                    severity_match += predicted[t] == truth[t]
                elif t in predicted:
                    counts[t][1] += 1
                elif t in truth:
                    counts[t][2] += 1
    tp, fp, fn = (sum(c[i] for c in counts.values()) for i in range(3))
    return {
        "defect_rate": rate,
        "worlds": len(seeds),
        "shipments_evaluated": shipments,
        "overall": _prf(tp, fp, fn),
        "by_type": {t: _prf(*counts[t]) for t in EXCEPTION_TYPES},
        "false_alerts_per_100_shipments": round(100.0 * fp / shipments, 3),
        "severity_agreement": round(severity_match / severity_total, 4) if severity_total else None,
    }


def alert_latency(n_shipments: int = 1000, repeats: int = 15) -> dict[str, Any]:
    """Wall-clock time from raw feed payloads to classified exceptions and KPIs."""
    world = generate_world(seed=101, n_shipments=n_shipments)
    feeds = inject_defects(world, DefectRates.uniform(DEFAULT_DEFECT_RATE), seed=202)
    timings = []
    for _ in range(repeats):
        start = time.perf_counter()
        analyze(feeds, world.as_of)
        timings.append((time.perf_counter() - start) * 1000.0)
    return {"shipments": n_shipments, "repeats": repeats,
            "median_ms": round(statistics.median(timings), 2), "max_ms": round(max(timings), 2),
            "min_ms": round(min(timings), 2)}


def integration_reliability(runs: int = 200, n_shipments: int = 150) -> dict[str, Any]:
    """Corrupt feeds at record and top level; the pipeline must finish and report every broken feed."""
    completed = misreported = unhandled = 0
    feeds_broken = records_quarantined = 0
    errors: list[str] = []
    for run in range(runs):
        world = generate_world(seed=5000 + run, n_shipments=n_shipments)
        defective = inject_defects(world, DefectRates.uniform(0.15), seed=run)
        corrupted = corrupt_top_level(defective, seed=run)
        try:
            snap = analyze(corrupted, world.as_of)
        except Exception as exc:  # noqa: BLE001 - any escape is exactly what this test counts
            unhandled += 1
            errors.append(f"run {run}: {type(exc).__name__}: {exc}"[:200])
            continue
        if snap.ok:
            completed += 1
        for name in SIGNAL_FEEDS:
            payload = corrupted.get(name)
            list_key = {"port_risk": "ports", "container_risk": "containers",
                        "reconciliation": "exceptions", "material_risk": "materials"}[name]
            usable = (isinstance(payload, dict) and payload.get("schema") == world.feeds[name]["schema"]
                      and isinstance(payload.get(list_key), list))
            feeds_broken += not usable
            if snap.feeds[name].available != usable:
                misreported += 1
            records_quarantined += len(snap.feeds[name].rejected)
    return {
        "runs": runs, "completed": completed, "unhandled_errors": unhandled,
        "completion_rate": round(completed / runs, 4),
        "feeds_broken_at_top_level": feeds_broken, "feed_status_misreported": misreported,
        "records_quarantined": records_quarantined, "error_samples": errors[:5],
    }


def run_validation() -> dict[str, Any]:
    seeds = range(1, 21)
    sweep = [detection_accuracy(rate, seeds) for rate in DEFECT_SWEEP]
    clean = sweep[0]
    default = next(s for s in sweep if s["defect_rate"] == DEFAULT_DEFECT_RATE)
    latency = alert_latency()
    reliability = integration_reliability()

    def check(name: str, value: float | None, limit: float, kind: str) -> dict[str, Any]:
        passed = value is not None and (value >= limit if kind == "min" else value <= limit)
        return {"criterion": name, "value": value, "threshold": limit, "direction": kind, "passed": bool(passed)}

    criteria = [
        check("A1 clean-feed precision", clean["overall"]["precision"], ACCEPTANCE["A1_clean_precision_min"], "min"),
        check("A1 clean-feed recall", clean["overall"]["recall"], ACCEPTANCE["A1_clean_recall_min"], "min"),
        check("A2 precision at 5% defects", default["overall"]["precision"], ACCEPTANCE["A2_defect_precision_min"], "min"),
        check("A2 recall at 5% defects", default["overall"]["recall"], ACCEPTANCE["A2_defect_recall_min"], "min"),
        check("A3 false alerts per 100 shipments at 5% defects", default["false_alerts_per_100_shipments"],
              ACCEPTANCE["A3_false_alerts_per_100_max"], "max"),
        check("A4 reliability: completion rate under corrupted feeds", reliability["completion_rate"],
              ACCEPTANCE["A4_reliability_completion_min"], "min"),
        check("A4 reliability: broken feeds misreported", float(reliability["feed_status_misreported"]), 0.0, "max"),
        check("A5 median latency, 1,000 shipments (ms)", latency["median_ms"], ACCEPTANCE["A5_latency_median_ms_max"], "max"),
        check("A6 severity agreement at 5% defects", default["severity_agreement"], ACCEPTANCE["A6_severity_agreement_min"], "min"),
    ]
    return {
        "data": "synthetic (seeded generator, supplychain360.demo_data)",
        "detection_sweep": sweep,
        "alert_latency": latency,
        "integration_reliability": reliability,
        "independent_user_testing": {"status": "not yet performed", "sessions": 0},
        "acceptance": criteria,
        "all_passed": all(c["passed"] for c in criteria),
    }
