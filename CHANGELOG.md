# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Planned
- Run the Docker image and `docker-compose.yml` end to end.
- Independent user testing sessions (see `docs/validation_protocol.md`, section 5).
- Join test against live exports from the four sibling projects on a shared dataset.
- Archive a release and add its DOI to `CITATION.cff`.

## [0.1.0] - 2026-12-12

First tagged release. Initial prototype.

### Added
- Feed contracts and tolerant loaders for shipments, port risk, container D&D risk,
  ERP-TMS reconciliation exceptions and material stockout risk.
- Rule-based exception classification (six exception types) with shipment status.
- Corrective-action recommendations and six downloadable exception-management protocols.
- Management KPIs and Markdown KPI report.
- Persistence with SQLAlchemy (SQLite default, PostgreSQL by `DATABASE_URL`), exception
  workflow (acknowledge / resolve / auto-clear / reopen).
- Append-only, hash-chained shipment event history with tamper verification.
- REST API (FastAPI), command-line interface, Streamlit dashboard.
- Seeded synthetic demo world with independent ground-truth labels and feed-defect injection.
- Validation harness, predefined acceptance criteria, generated validation report.

### Known gaps
- PostgreSQL path and Docker image not exercised in the development environment.
- No independent user testing, no external review, no archived release yet.
