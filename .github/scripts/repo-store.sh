#!/usr/bin/env bash
# Read and write one repo.tunaos.org prefix wherever the Worker serves it from.
#
# A prefix in workers/wrangler.toml's GHCR_ROUTES lives in GHCR, as the
# one-layer-per-file artifact scripts/ghcr_repo_mirror.py writes; every other
# prefix still lives in the R2 bucket. Publishers call this script instead of
# rclone, so routing a prefix moves its writes and its reads together.
#
#   repo-store.sh down PREFIX DIR [--exclude GLOB]...
#       Fill DIR with what is published under PREFIX. Exit 3 means nothing is
#       published there yet (rclone's "directory not found"), the first
#       publish every caller already handles. Any other failure is non-zero.
#   repo-store.sh up DIR PREFIX
#       Replace what is published under PREFIX with exactly DIR. In GHCR this
#       pushes, signs with cosign and verifies every file.
#
# R2 needs the "r2" rclone remote and R2_BUCKET. GHCR needs oras and cosign on
# PATH, GITHUB_TOKEN with packages: write, and id-token: write for cosign.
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
  case "$mode" in
    down) exec rclone sync "r2:${R2_BUCKET:?}/${prefix}/" "$dir" "$@" ;;
    up) exec rclone sync "$dir" "r2:${R2_BUCKET:?}/${prefix}/" ;;
  esac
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
