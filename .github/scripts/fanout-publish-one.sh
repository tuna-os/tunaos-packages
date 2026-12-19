#!/usr/bin/env bash
# Publish one fanout cell's wave: sync-down, sign+index, sync-up.
# Copied from publish-build-chain-rpms.yml's publish job so the fanout
# publisher carries the SAME #519 protections -- most importantly, a failed
# sync-down must stop everything BEFORE the destructive sync-up.
#
# Reads and writes go through repo-store.sh, so the prefix is published in
# GHCR where workers/wrangler.toml routes it; an unrouted prefix fails closed.
#
# env: REPO_PREFIX, STAGED (dir holding this cell's wave), DRY_RUN=true
# to skip the sync-up, and TARGET (optional) to apply
# manifests/withdrawn-packages.yaml's excludes for that target (#525) --
# build-chain-fanout.yml's publish job sets it to hummingbird, the only
# caller today.
set -euo pipefail

: "${REPO_PREFIX:?}" "${STAGED:?}"

if [[ -z "$(find "$STAGED" -name '*.rpm' ! -name '*.src.rpm' -print -quit 2>/dev/null)" ]]; then
    echo "::notice::no binary RPMs staged for ${REPO_PREFIX} -- skipping publish"
    exit 0
fi

repo="repo-${REPO_PREFIX//\//-}"
mkdir -p "$repo"

# NOT `|| true`. The sync-up later makes the bucket MATCH the local tree, so
# any object that failed to come down here would be DELETED there. That is
# how repo/10/x86_64 lost ~160 served package names (#519), and the same
# shape as #124 / INCIDENT-repo-wipe-gnome. repo-store.sh exit 3 is "nothing
# published yet" -- the legitimate first-publish case; everything else stops
# us.
set +e
bash .github/scripts/repo-store.sh down "${REPO_PREFIX}" "$repo/" --exclude "repodata/**"
_rc=$?
set -e
if (( _rc == 3 )); then
    echo "::notice::no existing objects at ${REPO_PREFIX} -- treating as first publish"
elif (( _rc != 0 )); then
    echo "::error::sync-down of ${REPO_PREFIX} failed (rc=${_rc}); refusing to continue -- the sync-up would DELETE every object that failed to come down"
    exit 1
fi
echo "synced down $(find "$repo" -name '*.rpm' | wc -l) RPM(s) from ${REPO_PREFIX}"

wave_args=(--staged "$STAGED" --repo "$repo" --subdir build-chain)
if [[ -n "${TARGET:-}" ]]; then
    python3 scripts/plan-withdrawn-excludes.py --target "$TARGET" --out /tmp/withdrawn-excludes.txt
    wave_args+=(--exclude-file /tmp/withdrawn-excludes.txt)
fi
bash scripts/publish-rpm-wave.sh "${wave_args[@]}"

if [[ "${DRY_RUN:-false}" == "true" ]]; then
    echo "::notice::dry run -- signed and indexed ${REPO_PREFIX} but synced nothing"
    exit 0
fi
bash .github/scripts/repo-store.sh up "$repo/" "${REPO_PREFIX}"
