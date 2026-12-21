# Design: Hummingbird per-desktop fan-out (#1409)

## Status

Approved (#1409 review, 2026-12-21). This is a design only: it does not change
the cells, manifests, workflows, or published repositories. Implementation
must follow the ownership, resume, and publication rules and the review gates
below, and is tracked separately.

## Decision

Run one logical Hummingbird cell per architecture as today, but schedule its
build as a dependency-aware shared-closure job followed by independent jobs for
the six desktop IDs: `gnome`, `kde`, `cosmic`, `niri`, `xfce`, and `tuna`.
Keep `bluefin`'s overlay roots and retained target roots in an explicit
non-desktop/overlay job; they are part of the current target closure and must
not disappear just because `hummingbird-desktop-roots.py --list` omits
`bluefin`.

The planner must use the dependency graph behind
`build-order-hummingbird-desktops.yml`, together with the desktop roots in
`manifests/hummingbird-desktops.yaml`. Treat the six desktop root sets as
separate consumer groups and the `bluefin`/retained-root set as one overlay
consumer group. Assign each build-order entry to exactly one owner:

- The shared job owns entries in the transitive build dependency closure of
  more than one consumer group, including dependencies shared by only a
  subset of desktops or by a desktop and the overlay.
- A desktop job owns entries needed by only that desktop.
- The overlay job owns entries needed only by the overlay consumer group.

This is a graph partition, not a division of the existing tiers by index,
package name, or runtime root alone. Preserve the manifest's topological
ordering, bootstrap passes, and repeated build entries. Dependencies of every
job must be available from the shared job, the architecture's served index,
or the target's existing consumed inputs. The desktop jobs must not depend on
another desktop job; any dependency needed across jobs belongs to the shared
closure. The shared job completes first, then the desktop and overlay jobs may
run concurrently.

Run the same graph plan separately for `x86_64` and `aarch64`. Keep the
existing `hummingbird-x86_64` and `hummingbird-aarch64` cell identities,
architecture-specific runners and images, and architecture-specific consumed
inputs (including the current empty utah repo on aarch64). The cells remain
the unit of scheduling, verification, and publication; desktop jobs are
internal work units, not new factory cells.

## Artifacts, cache, and resume

Keep the existing cell action key and its inputs unchanged: the cell's stable
identity, target, architecture, immutable build-image digest, build manifest,
declared source paths, dependency inputs, and `SOURCE_DATE_EPOCH`. Do not
derive a new cell key from the desktop ID or continuation suffix. In
particular, changing the key inputs to desktop-local source subsets would
invalidate the current partial-resume contract and could accept a partial
built from a different target closure.

Intermediate output must be namespaced by the existing cell identity,
architecture, desktop/overlay owner, and a deterministic digest of that
owner's ordered manifest entries; every intermediate also records the parent
cell action key. A single collector rejects mismatched keys or plan digests,
merges matching outputs, and writes the canonical `<base_id>-partial`
artifact using the existing cell-level resume identity. It is the only writer
of that canonical partial, avoiding concurrent overwrites by desktop jobs.
Intermediate desktop artifacts are partial progress only: they cannot create
a successful cell-level ActionResult or skip the full-cell verification gates.
The complete merged result still passes the existing validation,
installability, and publication checks before it is treated as complete.

## Merge and publication

Merge the shared, desktop, overlay, and retained-root outputs into one
candidate repository per architecture. Check RPM filename collisions and
index the merged candidate before running the existing Hummingbird
installability and cell verification gates. Publish once per architecture
through a single writer, preserving the existing publication concurrency
control; desktop jobs must never race to update the same package index.

The live destinations are GHCR-routed prefixes, not R2 buckets. Preserve this
mapping from `.github/workflows/build-chain-fanout.yml` and
`workers/wrangler.toml`:

| Cell architecture | Repository prefix | GHCR artifact |
| --- | --- | --- |
| `x86_64` | `hummingbird/20251124-x86_64` | `tuna-os/tunaos-repo/hummingbird-20251124-x86_64:current` |
| `aarch64` | `hummingbird/20251124-aarch64` | `tuna-os/tunaos-repo/hummingbird-20251124-aarch64:current` |

These are whole-architecture indexes. Do not create per-desktop prefixes or
mix artifacts between architectures.

## Review and implementation gates

Before implementation, review and test that:

1. Every occurrence in the unchanged build-order manifest is assigned exactly
   once, including bootstrap repetitions and entries rooted only by `bluefin`
   or retained target packages.
2. Each desktop's assigned entries plus the shared closure cover its full
   transitive build dependency closure, with no cross-desktop dependency
   hidden behind parallel execution.
3. Resume artifacts are rejected when either the parent cell action key or
   the deterministic owner-plan digest differs; concurrent jobs cannot write
   the same canonical partial.
4. The merged repository passes existing validation before a single
   architecture-specific publish, using only the two prefixes above.

The initial implementation must leave `build-order-hummingbird-desktops.yml`
and the two `manifests/package-builds.yaml` cells unchanged. This design does
not authorize changes to the timeout, continuation budget, or fail-fast
policy; measure the seven-day before/after workload separately.
