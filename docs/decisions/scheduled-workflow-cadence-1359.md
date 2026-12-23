# Scheduled workflow cadence (#1359)

## Decision

Stagger the source bump, Pages refresh, reproducibility verifier, and
Hummingbird installability schedules outside the 02:00-08:00 UTC window.
Reduce upstream drift polling from hourly to every six hours. The bump workflow
uses a stable workflow/ref concurrency group and never cancels an in-progress
run.

| Workflow | UTC schedule |
|---|---|
| Bump Stable Package Sources | Monday 09:23 |
| Pages | Daily 10:17 |
| Reproducibility Verifier | Monday 11:00 |
| Hummingbird installability | Daily 12:15 |
| Copy nvidia-driver-selinux for EL10 | Daily 13:40 |
| Upstream Drift | Every six hours at :25 |

## No reusable schedule gate

Do not attach `reusable-schedule-gate.yml` to scheduled workflows in this
repository. A successful run for the same commit does not prove that the work
is still current: these workflows inspect changing external state, including
upstream package releases and repository metadata, published repository
indexes, and sampled reproducibility ActionResults. Skipping on the commit SHA
would leave that state unmeasured. The package factory also deliberately runs
a canary on pushes but a full chain on schedule; treating the canary as proof
of a full scheduled run would drop required coverage. Without the gate, a
scheduled run with no successful run for its SHA proceeds normally, and the
existing push, pull-request, and manual-dispatch triggers remain unchanged.

## Measurement follow-up

The seven-day before/after comparison of job-min/day, jobs/run, peak concurrent
slots, wall critical path, and failure rate is a post-merge follow-up in
[tuna-os/ci's measurement log](https://github.com/tuna-os/ci/blob/main/docs/measurement.md),
using the baseline recorded for tuna-os/ci#29. This change does not claim that
the post-change window has been measured.
