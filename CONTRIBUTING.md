# Contributing

Contributions are welcome: bug reports, rule improvements, new feed adapters, documentation and
test data. This is an early prototype, so issues that describe how the tool behaves on *your*
kind of data are especially useful.

## Development setup

```bash
git clone https://github.com/rakib0123bd/supplychain360-open.git
cd supplychain360-open
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## Ground rules

1. **No real company data in the repository.** Sample data must be synthetic and labelled
   `"data_label": "synthetic"`, or public with its source and licence documented.
2. **No fabricated results.** Numbers in the README, docs and reports must come from code in this
   repository. If you change the classifier, the generator or the harness, re-run
   `python scripts/build_validation_report.py` and commit the regenerated report, including any
   criterion that now fails.
3. **Acceptance criteria are not tuned to results.** Changes to `ACCEPTANCE` in
   `src/supplychain360/validation.py` need a new protocol version and a `CHANGELOG.md` entry
   explaining why.
4. **Rules stay inspectable.** A new exception rule needs a hand-specified test in
   `tests/test_classify.py`, a protocol entry in `protocols.py` and a line in `docs/methodology.md`.
5. Every change needs tests; `pytest` must pass.

## Reporting a problem

Open an issue with the feed snippet (anonymised or synthetic) that reproduces it, the `as_of`
date used, what you expected and what happened.

## Reviews and user feedback

Independent technical reviews and user-testing notes are recorded under `docs/reviews/` using the
template there. Only genuine, dated, attributable feedback is accepted.
