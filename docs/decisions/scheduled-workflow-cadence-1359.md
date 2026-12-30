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
| Upstream Shadowing | Daily 14:45 |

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

## Missing scheduled runs, 2026-12-22..28 (#1613)

In this UTC window, `upstream-drift.yml` (`25 */6 * * *`) and `converge.yml`
(`30 10 * * *`) delivered at most one scheduled run between them. The source is
tuna-os/ci run 52545561197, recorded by tuna-os/ci#221 in the measurement log
linked above. That data is partial.

- **`converge.yml`** is kept `disabled_manually` on purpose (see
  [the package factory notes](../PACKAGE_FACTORY.md) and
  [the roadmap](../../ROADMAP.md), related to #821). No scheduled runs are
  expected from it, and it stays disabled.
- **`upstream-drift.yml`** is also disabled on GitHub. On or about 2026-12-30,
  GitHub refused a `workflow_dispatch` of it with HTTP 422, `Cannot trigger a
  'workflow_dispatch' on a disabled workflow`. No run of it on `main` started
  during a 26h wait either, despite the cron above.

The repository records no reason for disabling `upstream-drift.yml`. Who
disabled it, when, and whether its state is `disabled_manually` or
`disabled_inactivity` are not known. Disablement is the likely explanation for
its 2026-12-22..28 gap, but it has not been confirmed for that window.

While the workflow is disabled, the revision-gated gap re-measurement does not
run on schedule. The upstream shadowing check does: `upstream-shadowing.yml`
runs it daily at 14:45 UTC (#1637). That workflow has only `contents: read`. It
writes the findings to the job summary and keeps the JSON report as an
artifact. Findings do not fail the run, but an unreadable index does.

Remaining step: someone with Actions write access runs
`gh workflow enable upstream-drift.yml`, then confirms that a run succeeds.
