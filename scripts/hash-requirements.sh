#!/usr/bin/env bash
# Regenerate a hashed requirements file from its pinned names (#1037).
#
#   scripts/hash-requirements.sh requirements-publish.txt
#   scripts/hash-requirements.sh requirements-ci.txt
#
# The input is the matching .in file (requirements-publish.in,
# requirements-ci.in) and the output carries the SHA-256 of every file PyPI
# publishes for every pinned version: all wheels (so any runner Python and
# architecture finds one) and the source archive (so a platform with no
# wheel fails closed instead of building an unverified package). pip's
# `--require-hashes` then refuses an install that no hash covers.
#
# Run this after Renovate bumps a pin, then read the diff: a new hash for the
# same version means PyPI replaced a published file, which needs an
# explanation before it is accepted.
set -euo pipefail

target=${1:?usage: scripts/hash-requirements.sh <requirements file>}
[ -f "$target" ] || { echo "no such file: $target" >&2; exit 2; }

repo_root=$(git -C "$(dirname "$target")" rev-parse --show-toplevel)
target_abs=$(readlink -f "$target")

case "$(basename "$target_abs")" in
    requirements-ci.txt)
        source="$repo_root/requirements-ci.in"
        header='# Pinned validation tools for CI. Install with hashes (#1037):
#   python3 -m pip install --require-hashes -r requirements-ci.txt
#
# Generated from requirements-ci.in by scripts/hash-requirements.sh.
# Every requirement names one exact version and the SHA-256 of every file
# PyPI publishes for it (all wheels plus the sdist). A package rename or a
# new PyPI file makes pip refuse the install until the hashes are
# regenerated, which is the point.'
        ;;
    requirements-publish.txt)
        source="$repo_root/requirements-publish.in"
        header='# Pinned installs for workflow jobs that hold the signing key, an OIDC write
# token, or any other publishing credential (#1037). Install with hashes:
#   python3 -m pip install --require-hashes -r requirements-publish.txt
#
# Level 1 of the #1037 ruling: a job with a non-GITHUB_TOKEN secret or any
# write permission installs only from a file with hashes. Generated from
# requirements-publish.in by scripts/hash-requirements.sh; every requirement
# names one exact version and the SHA-256 of every file PyPI publishes for it
# (all wheels plus the sdist). Renovate bumps the versions; regenerate the
# hashes when it does.'
        ;;
    *)
        echo "no .in file and header template for $target; add them to $0" >&2
        exit 2
        ;;
esac
[ -f "$source" ] || { echo "no input file: $source" >&2; exit 2; }

uv_bin=$(command -v uv || true)
if [ -z "$uv_bin" ]; then
    echo "uv is required (https://docs.astral.sh/uv/): it resolves the full dependency set" >&2
    exit 2
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Universal mode resolves one file for every platform and Python version.
"$uv_bin" pip compile "$source" --universal --generate-hashes \
    --python-version 3.12 --quiet -o "$tmp/hashed.txt"
{
    printf '%s\n\n' "$header"
    grep -v '^#' "$tmp/hashed.txt"
} > "$tmp/body.txt"

# uv lists wheels; add each pinned version's source archive too.
python3 - "$tmp/body.txt" <<'PY'
import json, re, sys, urllib.request
from pathlib import Path

path = Path(sys.argv[1])
lines = path.read_text().splitlines()
known = set(re.findall(r"--hash=sha256:([0-9a-f]{64})", "\n".join(lines)))
out = []
pin = re.compile(r"^([A-Za-z0-9._-]+)==([^ \\]+)")
for line in lines:
    out.append(line)
    match = pin.match(line)
    if not match:
        continue
    name, version = match.groups()
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json") as response:
        published = json.load(response)
    for artifact in published["urls"]:
        digest = artifact["digests"]["sha256"]
        if artifact["packagetype"] == "sdist" and digest not in known:
            out.append(f"    --hash=sha256:{digest} \\")
            known.add(digest)
path.write_text("\n".join(out) + "\n")
PY

cp "$tmp/body.txt" "$target_abs"
echo "wrote $target"