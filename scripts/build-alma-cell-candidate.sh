#!/usr/bin/env bash
# Build the siblings an Alma cell's install check needs (`ci.alma_candidate`).
#
# Usage: build-alma-cell-candidate.sh RECIPE OUTPUT_DIR
# The last line on stdout is the signed repository, or empty when the recipe
# does not ask for one. All other output goes to stderr.
#
# Alma has no published index, and docs/ALMA-PACKAGE-SUPPLY.md does not let a
# restored RPM stand in for a rebuild. So the packages are built in this run,
# signed with a key made for this run, and never placed below artifacts/,
# which is what the cell caches, uploads and attests.
set -eEuo pipefail
recipe=${1:?}
out=${2:?}
: "${TARGET:?}" "${ARCHITECTURE:?}" "${IMAGE:?}"
exec 3>&1 1>&2

# A bounded re-run of the cell starts again from an empty repository.
[[ ! -e $out ]] || sudo rm -rf -- "$out"
python3 scripts/alma-cell-candidate.py --recipe "$recipe" --target "$TARGET" \
  --architecture "$ARCHITECTURE" --image "$IMAGE" --output "$out"
if [[ ! -s $out/plan.json ]]; then
  echo >&3
  exit 0
fi

if ! command -v createrepo_c >/dev/null || ! command -v rpmsign >/dev/null; then
  sudo apt-get update -q
  sudo apt-get install -y -q createrepo-c rpm gnupg
fi
private=$(mktemp -d "${RUNNER_TEMP:-/tmp}/alma-cell-private.XXXXXXXX")
state="$private/state"
cleanup() {
  local result=$?
  gpgconf --homedir "$state/gnupg" --kill gpg-agent || true
  rm -rf -- "$private"
  # Containers write as root; the failure upload has to read these files.
  sudo chown --no-dereference -R "$(id -u):$(id -g)" "$out" || result=1
  exit "$result"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

python3 scripts/candidate-rpm-repository.py init --state "$state" --repo "$out/repo"
python3 scripts/candidate-rpm-repository.py index --state "$state" --repo "$out/repo"
CHAIN_STARTED_MONOTONIC="$(python3 -c 'import time; print(time.monotonic())')"
export CHAIN_STARTED_MONOTONIC
python3 scripts/run-alma-recipe-chain.py --plan "$out/plan.json" --repo "$out/repo" \
  --state "$state" --meta "$out/meta" --work "$out/work" --output "$out/result.json" \
  --engine docker
# The chain exits 0 when it stops at its time budget.
python3 - "$out/result.json" <<'PY'
import json
import sys
if json.load(open(sys.argv[1])).get('chainComplete') is not True:
    raise SystemExit('Alma candidate chain stopped before it built every dependency')
PY
printf '%s\n' "$out/repo" >&3
