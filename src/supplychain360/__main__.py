"""Command-line interface: ``python -m supplychain360 <command>``."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from .classify import EXCEPTION_TYPES
from .demo_data import DEMO_AS_OF, DEMO_SEED, generate_world
from .feeds import FEED_NAMES
from .kpi import kpi_report_markdown
from .protocols import protocol_markdown
from .tower import ControlTower, analyze, make_engine


def read_feed_dir(directory: Path) -> dict[str, Any]:
    """Read ``<feed name>.json`` files from a directory. Unreadable files become unavailable feeds."""
    payloads: dict[str, Any] = {}
    for name in FEED_NAMES:
        path = directory / f"{name}.json"
        if not path.exists():
            continue
        try:
            payloads[name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payloads[name] = None
    return payloads


def _cmd_demo(args: argparse.Namespace) -> int:
    world = generate_world(seed=args.seed, n_shipments=args.shipments, as_of=date.fromisoformat(args.as_of))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, payload in world.feeds.items():
        (out / f"{name}.json").write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    (out / "ground_truth.json").write_text(json.dumps(world.truth, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {len(world.feeds)} SYNTHETIC feeds and ground_truth.json to {out}")
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    payloads = read_feed_dir(Path(args.dir))
    as_of = date.fromisoformat(args.as_of)
    if args.database_url:
        snap = ControlTower(make_engine(args.database_url)).ingest(payloads, as_of, actor="cli")
    else:
        snap = analyze(payloads, as_of)
    if not snap.ok:
        print(f"ERROR: {snap.error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"kpis": snap.kpis, "feed_status": snap.feed_status}, indent=2))
    else:
        print(kpi_report_markdown(snap.kpis, snap.feed_status, snap.data_label))
    return 0


def _cmd_protocols(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for exception_type in EXCEPTION_TYPES:
        (out / f"protocol_{exception_type.lower()}.md").write_text(protocol_markdown(exception_type), encoding="utf-8")
    print(f"Wrote {len(EXCEPTION_TYPES)} protocols to {out}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    from .validation import run_validation

    result = run_validation()
    print(json.dumps(result, indent=2))
    return 0 if result["all_passed"] else 1


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("supplychain360.api:create_app", factory=True, host=args.host, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="supplychain360", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="write the seeded SYNTHETIC demo feeds to a directory")
    demo.add_argument("--out", default="data/sample")
    demo.add_argument("--seed", type=int, default=DEMO_SEED)
    demo.add_argument("--shipments", type=int, default=300)
    demo.add_argument("--as-of", default=DEMO_AS_OF.isoformat())
    demo.set_defaults(func=_cmd_demo)

    run = sub.add_parser("analyze", help="classify exceptions and print KPIs for a directory of feed files")
    run.add_argument("--dir", default="data/sample")
    run.add_argument("--as-of", default=DEMO_AS_OF.isoformat())
    run.add_argument("--json", action="store_true")
    run.add_argument("--database-url", help="also persist exceptions and events to this database")
    run.set_defaults(func=_cmd_analyze)

    protocols = sub.add_parser("protocols", help="write the exception-management protocols as Markdown files")
    protocols.add_argument("--out", default="examples/protocols")
    protocols.set_defaults(func=_cmd_protocols)

    validate = sub.add_parser("validate", help="run the synthetic validation harness (exit code 1 if a criterion fails)")
    validate.set_defaults(func=_cmd_validate)

    serve = sub.add_parser("serve", help="start the REST API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
