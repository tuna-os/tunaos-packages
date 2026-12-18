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

CI is not switched over yet (agents may not edit `.github/workflows/`). A
human should change the 'Run pytest' step in `.github/workflows/lint.yml` to
`python3 -m pytest tests/ -n auto -v --tb=short`, and add `cache: pip` with
`cache-dependency-path: requirements-ci.txt` to its `setup-python` step.
