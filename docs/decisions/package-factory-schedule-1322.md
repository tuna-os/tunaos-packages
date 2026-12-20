# Package Factory schedule: pause nightly, verifier weekly (#1322)

## Baseline (from the issue)

- Package Factory scheduled runs: 20 of the last 21 failed, 0 succeeded in the sampled window.
- Wall time median 927 min; sampled runs used 1,879 / 897 job-min.
- Cells were cancelled at 360-362 min, holding runner slots for 6 h (runs 49902903150, 49729491452).
- Reproducibility Verifier: failed 18/18 daily runs, 42-46 job-min per run.
- Estimated waste: 900-1,400 job-min/day.

## What changed

- `package-factory.yml`: the daily `0 12 * * *` cron (family=hummingbird-desktops) is removed. The Sunday `0 3 * * 0` cron (engine=build-chain) stays and still includes hummingbird-desktops, so no family loses scheduled coverage. The `*)` arm of the selector `case` is kept, so the nightly returns by restoring one line.
- `reproducibility-verifier.yml`: cron changed from daily to weekly (`0 7 * * 1`).

## Deferred

- `timeout-minutes: 360` in `package-factory-cell.yml` is unchanged. Full-chain cells are designed to outlive the timeout and resume from partial artifacts (#480); halving it adds continuation hops rather than saving minutes.
- `fail-fast: false` is unchanged. Fail-fast would cancel independent families, which drops coverage without an explicit decision.
- The hummingbird cells taking 3-6 h against ~110 min for siblings need a separate investigation.

## Re-enable criterion

Restore the nightly once two consecutive weekly Package Factory runs are green. The verifier returns to daily on a maintainer's decision once it passes.

## Measurement plan

Over at least 7 days before and after the change, record: job-min/day, jobs/run, peak concurrent slots, wall critical path, and failure rate. Issue #1322 stays open for this measurement and the hummingbird follow-up.
