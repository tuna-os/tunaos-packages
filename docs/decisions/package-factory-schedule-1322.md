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
- No timeout or fail-fast change is made as part of the Hummingbird investigation below.

## Hummingbird cell imbalance

Both `hummingbird-x86_64` and `hummingbird-aarch64` in
`manifests/package-builds.yaml` run the same 30-tier
`build-order-hummingbird-desktops.yml` chain. Counting each package `path`
entry (including repeated paths used for bootstrap builds) and cross-checking
the totals with `scripts/parse-build-order.py --all` gives:

| Factory cell(s) | Manifest | Package build entries (unique paths) | Populated tiers |
|---|---|---:|---:|
| `hummingbird-x86_64`, `hummingbird-aarch64` | `build-order-hummingbird-desktops.yml` | 761 (761) | 30 |
| `gnome50-el10-{x86_64,aarch64}`, `gnome50-{alma10,alma10-kitten}-{x86_64,aarch64}` | `build-order.yml` | 61 (59) | 19 |
| `gnome51-el10-{x86_64,aarch64}`, `gnome51-{alma10,alma10-kitten}-{x86_64,aarch64}` | `build-order-gnome51.yml` | 60 (57) | 17 |
| `xfce-{el10,eln}-{x86_64,aarch64}` | `build-order-xfce.yml` | 35 (35) | 13 |
| `xfce-{alma10,alma10-kitten}-{x86_64,aarch64}` | `build-order-xfce.yml` | 34 (34) | 12 |
| `fprintd-el10-x86_64` | `build-order-fprintd.yml` | 2 (2) | 2 |

The XFCE Alma cells omit `gtkgreet`, leaving its tier empty. The fprintd
aarch64 cell uses a separate `build-order-fprintd-aarch64.yml` and is not in
this comparison. The table counts manifest build entries, not fresh CI
durations; the 761-entry Hummingbird chain is over 12 times the size of either
GNOME chain and has more sequential tier barriers. The ~680-package figure in
`docs/hummingbird-throughput.md` is an older estimate: the current manifest
has 761 distinct package paths. At that document's historical 126-second mean,
761 entries imply about 26.6 hours of aggregate mock work if serialized. This
is an extrapolation, not a new CI timing or a wall-clock prediction; the issue's
3-6 hour Hummingbird versus ~110 minute sibling timings still need live-run
measurement.

Options for a separately reviewed throughput change:

- **Per-desktop fan-out — recommended.** Independent desktop jobs shorten the
  critical path by building desktop closures concurrently. The existing
  throughput analysis estimates five concurrent runners for `desktop: all`;
  repeated bootstrap work costs about 40 runner-minutes in total, plus runner
  startup and coordination. The split must preserve the shared dependency
  closure, architecture-specific GHCR destinations, and cache/resume identity;
  see the proposed design in
  [`package-factory-desktop-fanout-1409.md`](package-factory-desktop-fanout-1409.md).
- **Tier sharding.** Existing band/shard machinery can divide large tiers
  (including Hummingbird's 248-entry `layer-00`) across runners while keeping
  tier order. This adds runner setup and requires collecting each band's
  outputs before dependent bands proceed; it also leaves the serial tier
  barriers in place.
- **Continuation tuning.** Smaller build budgets can defer work before the
  360-minute hard timeout and avoid losing an entire timed-out job. They do not
  parallelize the chain or reduce its total package work, and add continuation
  startup and artifact-resume overhead.

Recommend per-desktop fan-out as the next structural change, subject to
maintainer review of the design's publication and resume-key behavior. Keep
the current cells, manifests, timeout, and fail-fast policy unchanged in this
analysis-only change; retain the seven-day before/after measurement below as a
maintainer follow-up.

## Re-enable criterion

Restore the nightly once two consecutive weekly Package Factory runs are green. The verifier returns to daily on a maintainer's decision once it passes.

## Measurement plan

Over at least 7 days before and after the change, record: job-min/day, jobs/run, peak concurrent slots, wall critical path, and failure rate. Issue #1322 stays open for this measurement and the hummingbird follow-up.
