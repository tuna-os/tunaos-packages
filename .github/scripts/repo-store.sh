#!/usr/bin/env bash
# Read and write one repo.tunaos.org prefix wherever the Worker serves it from.
#
# Every package prefix lives in GHCR, as the one-layer-per-file artifact
# scripts/ghcr_repo_mirror.py writes, at the reference workers/wrangler.toml's
# GHCR_ROUTES names for it. Publishers call this script so the Worker's routes
# decide where they read and write: the publisher and repo.tunaos.org always
# agree on one origin.
#
# A prefix with no route fails closed. Publishers no longer write to the R2
# bucket at all; add the route in workers/wrangler.toml before publishing a
# new prefix (and copy any existing R2 tree first with
# mirror-r2-prefix-to-ghcr.yml).
#
#   repo-store.sh down PREFIX DIR [--exclude GLOB]...
#       Fill DIR with what is published under PREFIX. Exit 3 means nothing is
#       published there yet, the first publish every caller already handles.
#       Any other failure is non-zero.
#   repo-store.sh up DIR PREFIX
#       Replace what is published under PREFIX with exactly DIR: push, sign
#       with cosign and verify every file.
#
# Needs oras and cosign on PATH, GITHUB_TOKEN with packages: write, and
# id-token: write for cosign.
set -euo pipefail

mode=${1:?down or up}
shift
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
mirror() { python3 "$here/scripts/ghcr_repo_mirror.py" "$@"; }

case "$mode" in
  down) prefix=${1:?prefix}; dir=${2:?dir}; shift 2 ;;
  up) dir=${1:?dir}; prefix=${2:?prefix}; shift 2 ;;
  *) echo "repo-store.sh: unknown mode $mode" >&2; exit 2 ;;
esac
prefix=${prefix#/}
prefix=${prefix%/}
ref=$(mirror route --prefix "$prefix")

if [ -z "$ref" ]; then
  echo "::error::${prefix} is not in GHCR_ROUTES; add a route in workers/wrangler.toml before publishing" >&2
  exit 2
fi

repository=${ref%:*}
tag=${ref##*:}
echo "${prefix}/ is served from ghcr.io/${ref}" >&2
case "$mode" in
  down)
    excludes=()
    while [ $# -gt 0 ]; do
      case "$1" in
        --exclude) excludes+=(--exclude "${2:?}"); shift 2 ;;
        *) echo "repo-store.sh: down takes only --exclude, not $1" >&2; exit 2 ;;
      esac
    done
    digest=$(mirror pull --destination "$dir" --repository "$repository" \
      --tag "$tag" "${excludes[@]}")
    [ -n "$digest" ] || exit 3
    ;;
  up)
    echo "${GITHUB_TOKEN:?}" | oras login ghcr.io -u "${GITHUB_ACTOR:?}" --password-stdin
    echo "${GITHUB_TOKEN}" | cosign login ghcr.io -u "${GITHUB_ACTOR}" --password-stdin
    digest=$(mirror push --tree "$dir" --repository "$repository" --tag "$tag")
    COSIGN_YES=true cosign sign "ghcr.io/${repository}@${digest}"
    mirror verify --tree "$dir" --repository "$repository" --digest "$digest"
    if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
      echo "### repo.tunaos.org/${prefix}/ updated: ghcr.io/${repository}@${digest}" >> "$GITHUB_STEP_SUMMARY"
    fi
    ;;
esac
