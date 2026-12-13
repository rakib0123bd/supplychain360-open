# Limitations

Read this before relying on the software or citing its results.

## Evidence

- **Synthetic data only.** Every result in this repository comes from a seeded generator. There is no evidence
  yet about performance on real shipment, port, tariff, ERP or inventory data.
- **The validation is a consistency and robustness check.** Ground truth and classifier implement the same
  written rules (independently coded). Agreement shows the rules are implemented as written. It does not show
  that the rules are the right ones for a given business, or that acting on the alerts saves money or prevents
  downtime.
- **Injected defects are simplistic**: independent and uniform. Real feed failures come in bursts (an interface
  down for a day, one carrier's data late), which can remove all signals for a group of shipments at once.
- **No user testing.** Nobody outside development has used the dashboard under observation. Usability,
  workload and alert fatigue are unknown.
- **No independent review.** The exception-management protocols were written for this project and have not
  been reviewed by logistics practitioners or legal counsel.

## Method

- **Garbage in, garbage out.** The control tower trusts upstream risk levels. A wrong port-risk score or a
  wrong last-free-day passes straight through. Each upstream project documents its own validation.
- **Missing data looks like good news.** A dropped record produces no alert. The feed-status panel shows
  feed-level outages and counts of rejected records, but a feed that is silently *incomplete* cannot be
  detected from inside this tool.
- **Fixed alert levels.** Only high and critical upstream levels raise exceptions. Delay thresholds are
  configurable; the level cut-off is not, in this version.
- **Simple delay definition.** ETA slip against a single planned ETA. No distinction between ocean, rail and
  final-mile legs, and no re-baselining when a plan is legitimately changed.
- **One port per shipment.** Transshipment and origin-port congestion are not modelled.
- **Linking is by identifiers.** Shipment id, PO number and container number must match exactly across feeds.
  There is no fuzzy matching here (that is ERP-TMS Bridge's job).
- **D&D exposure is whatever the feed projects.** This tool adds the numbers up; it does not compute tariffs.

## Software

- **No authentication or authorisation.** The API and dashboard have no login. The `actor` recorded in the
  event history is self-declared. Run on a trusted network only. Do not expose to the internet.
- **Event history is tamper-evident, not tamper-proof.** See `docs/methodology.md`, section 5.
- **Single writer assumed.** Two processes ingesting into the same database at the same time could interleave
  events; concurrent writers are not handled.
- **PostgreSQL barely exercised.** The code uses portable SQLAlchemy Core. One end-to-end test runs against
  PostgreSQL 16 in CI and passed on its first run (2026-12-13 (UTC)); nothing else has been run on PostgreSQL.
- **Docker built, not run.** The CI job that builds the image passed on its first run (2026-12-13 (UTC)). The
  container has not been started and `docker-compose.yml` has not been exercised.
- **Scale.** Tested up to a few thousand shipments in memory. Each ingest replaces the shipment snapshot; there
  is no incremental ingest and no archival of old shipments.
- **The dashboard keeps its workflow state in memory** (an in-process SQLite database). Restarting it resets
  acknowledgements. Use the API with a file or server database for anything you need to keep.
- **Sibling integration is at the file-format level.** Example exports from the sibling projects load through
  the feed validators, but the five projects have not yet been run together on one shared dataset, so
  cross-project identifier matching has not been demonstrated end to end.

## Scope

- Not a transportation management system: no booking, tendering, rating or document handling.
- Not a forecasting tool: it predicts nothing itself.
- Not legal advice: regulatory notes in the protocols point to the rule; they do not interpret it.
- Decision support only: a person must confirm every alert before acting on it.
