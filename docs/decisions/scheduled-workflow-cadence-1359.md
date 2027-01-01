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

The Upstream Drift schedule is inactive while the workflow is disabled (see
[Missing scheduled runs](#missing-scheduled-runs-2026-12-2228-1613)).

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

The public GitHub Actions API, read on 2026-12-30, explains the gap.

- Both `upstream-drift.yml` and `converge.yml` report state
  `disabled_manually`.
- GitHub shows the last state change of each on 2026-10-15. Upstream Drift
  changed at 16:26:22Z and Converge at 16:26:26Z. This is before the window.
- The newest scheduled runs of each in the run history are dated 2026-10-15.

The runs are missing because the workflows are disabled. GitHub did not drop or
delay their schedules, and the cron stagger is not the cause.

While Upstream Drift is disabled, the revision-gated gap re-measurement does not
run on schedule. The upstream shadowing check does: `upstream-shadowing.yml`
runs it daily at 14:45 UTC (#1637). That workflow has only `contents: read`. It
writes the findings to the job summary and keeps the JSON report as an
artifact. Findings do not fail the run, but an unreadable index does.

Who disabled the workflows is not recorded. Why `upstream-drift.yml` was
disabled is not recorded either. For `converge.yml`, see
[the package factory notes](../PACKAGE_FACTORY.md) and
[the roadmap](../../ROADMAP.md), related to #821.

The newest Upstream Drift run failed in the step "Are we shadowing anything
upstream has since fixed". Its detect, re-measure and propose steps succeeded.

**Decision** (hive-lite, on the maintainer's behalf): both workflows stay
disabled. While Upstream Drift is disabled, the scheduled gap re-measurement does
not run; the shadowing check runs from `upstream-shadowing.yml`. Anyone who
re-enables Upstream Drift uses `gh workflow enable upstream-drift.yml` and reads
the shadowing report from the first run.
