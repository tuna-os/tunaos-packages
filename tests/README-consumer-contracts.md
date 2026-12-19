# Factory consumer contract tests

`tests/consumer-source.json` pins the TunaOS schemas and validators used by
factory tests. CI checks out that exact revision before pytest.

For a local checkout of the recorded revision, run:

```sh
TUNAOS_CONSUMER_ROOT=/path/to/pinned/tunaos just check
```

Alternatively prepare the same checkout at `.test-deps/tunaos`. Tests verify
its full commit identity and perform no network fetches. Install the pinned
Python tools from `requirements-ci.txt`. Update the source pin when changing
the shared contract interface; publish the TunaOS commit before dependent CI.

## Running the suite in parallel (pytest-xdist)

`pytest-xdist` is pinned in `requirements-ci.txt`. The suite is xdist-safe:
`PYTHONPATH=scripts:. python3 -m pytest tests/ -n auto -p no:randomly` gives the
same results as a serial run (checked for the whole suite; the only failures
either way need `dpkg-deb` or the pinned consumer checkout above).

New tests must stay xdist-safe: use `tmp_path` / `monkeypatch` rather than
fixed paths, fixed ports, the repo working tree or global state, and do not
depend on test order.

CI runs the suite with `-n auto` (the 'Run pytest' step in
`.github/workflows/lint.yml`) and caches pip downloads via `cache: pip` keyed on
`requirements-ci.txt` in the `setup-python` step.

To measure the effect (job-minutes, failure rate, wall time, peak slots, 7 days
before vs after the #1334 cutover), dispatch the report-only workflow
`measure-python-tests-ci.yml` (Actions tab, or
`gh workflow run measure-python-tests-ci.yml`) once the window has closed. It
runs `scripts/measure-python-tests-ci.py`, writes the table to the job summary
and uploads the JSON as an artifact.
