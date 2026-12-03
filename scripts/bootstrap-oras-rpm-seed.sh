#!/usr/bin/env bash
# One-time ORAS seed for an admitted rpm cell that has no image yet.
#
# publish-oras-rpm.sh never bootstraps from empty and never falls back to R2:
# it requires the cell's tag to equal a cosign-verified seed digest. The
# hummingbird cell had no image (every legacy OCI step failed, run
# 43641087208), so the owner approved one bootstrap on 2026-12-02: the
# current R2 tree as served at SOURCE_URL, plus the staged wave, published
# once as the signed seed. The incremental ORAS lane takes over from it.
#
# The tree is the utah-packages shape: the newest build of each (name, arch),
# without debug packages (select-current-rpms.py). 6,284 RPMs and 6.8 GB of
# the 14,321 the prefix held, so it fits one layer under the 9 GB policy, led
# by a repodata-only layer. Run only under the workflow's publish-rpms lock.
set -euo pipefail
export LC_ALL=C
: "${CELL:?}" "${ARCH:?}" "${BUILD_MANIFEST:?}" "${SOURCE_URL:?}"
: "${GITHUB_REPOSITORY:?}" "${GITHUB_RUN_ID:?}" "${GITHUB_RUN_ATTEMPT:?}"
: "${ORAS_WORKDIR:?}" "${GITHUB_OUTPUT:?}"
[[ "$CELL" =~ ^[a-z0-9][a-z0-9._-]{0,95}$ ]]
[[ "$ARCH" = x86_64 || "$ARCH" = aarch64 ]]
[[ "$SOURCE_URL" =~ ^https://repo\.tunaos\.org/[a-z0-9._/-]+/$ ]]
[[ "$(oras version | awk '/^Version:/{print $2}')" = 1.3.4 ]]
image="ghcr.io/${GITHUB_REPOSITORY%/*}/tunaos-packages"
image="${image,,}"
identity="https://github.com/${GITHUB_REPOSITORY}/.github/workflows/publish-build-chain-rpms.yml@refs/heads/main"

# Bootstrap exactly once: an existing tag is a seed, and seeds move only
# through the incremental lane.
tag_absent() {
  local out
  if out=$(oras manifest fetch --descriptor "${image}:${CELL}" 2>&1); then
    return 1
  fi
  grep -qiE 'not found|manifest unknown' <<<"$out"
}
tag_absent || { echo "::error::${image}:${CELL} exists or cannot be read; a bootstrap never replaces a seed" >&2; exit 1; }

if [[ ! -d staged ]] || [[ -z "$(find staged -name '*.rpm' -print -quit)" ]]; then
  echo "::error::no staged wave; the bootstrap must carry the build it was approved with" >&2
  exit 1
fi

# The served tree, newest build per package.
mkdir -p source repo
curl -fsS --retry 5 -o source/repomd.xml "${SOURCE_URL}repodata/repomd.xml"
primary=$(grep -oE 'repodata/[a-f0-9]+-primary\.xml\.(gz|zst)' source/repomd.xml | head -n 1)
test -n "$primary"
curl -fsS --retry 5 -o "source/$(basename "$primary")" "${SOURCE_URL}${primary}"
python3 scripts/select-current-rpms.py select --primary "source/$(basename "$primary")" > source/select.txt
count=$(wc -l < source/select.txt)
test "$count" -gt 0
while IFS= read -r href; do
  # A '..' path component is unsafe; '..' inside a file name is not
  # (publish-rpm-wave.sh renamed libsigc++20 to libsigc..20).
  [[ "$href" =~ ^[A-Za-z0-9._+^~/-]+\.rpm$ && "/$href/" != */../* && "$href" != /* ]] ||
    { echo "unsafe href: $href" >&2; exit 1; }
done < source/select.txt
# shellcheck disable=SC2016
xargs -P 16 -I{} sh -c 'mkdir -p "repo/$(dirname "$1")" && curl -fsS --retry 5 -o "repo/$1" "$2$1"' _ {} "$SOURCE_URL" < source/select.txt
test "$(find repo -name '*.rpm' | wc -l)" -eq "$count"
echo "downloaded ${count} current RPM(s) from ${SOURCE_URL}"

# Only this cell's dist and architecture from the staged wave.
dist=$(bash scripts/build-chain.sh --manifest "$BUILD_MANIFEST" --print-dist)
test -n "$dist"
while IFS= read -r -d '' package; do
  package_arch=$(rpm -qp --nosignature --qf '%{ARCH}' "$package")
  release=$(rpm -qp --nosignature --qf '%{RELEASE}' "$package")
  [[ "$package_arch" = "$ARCH" || "$package_arch" = noarch ]]
  [[ "$release" = *"$dist" || "$release" = *"$dist".* ]]
done < <(find staged -name '*.rpm' ! -name '*.src.rpm' -print0)

# A tree with no repodata has nothing for prune to read; index it first.
createrepo_c --quiet repo
# Hold back, before pruning, the builds that would break the served tree
# (run 47037182880: libcdio's soname move broke gvfs), as utah-packages does;
# their previous builds stay. Then replace what the rest supersedes.
python3 scripts/hold-back-breaking-builds.py --repo repo --staged staged --held held
python3 scripts/select-current-rpms.py prune --repo repo --staged staged
excludes=()
[[ -s "${EXCLUDE_FILE:-}" ]] && excludes=(--exclude-file "$EXCLUDE_FILE")
bash scripts/publish-rpm-wave.sh --staged staged --repo repo --subdir build-chain \
  --evict-foreign "${excludes[@]}"
bash scripts/verify-native-rpm-repository.sh repo "$ARCH"

python3 scripts/oras_distribution.py prepare --repository repo \
  --layout "$ORAS_WORKDIR/layout" --format rpm --target "$CELL" \
  --architecture "$ARCH" --metadata-layer > candidate.digest
staging="${CELL}-oras-bootstrap-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
oras cp --from-oci-layout "$ORAS_WORKDIR/layout:repository" "${image}:${staging}"
rm -rf "$ORAS_WORKDIR/layout"
ref="${image}@$(cat candidate.digest)"
cosign sign --yes "$ref"
TMPDIR="$ORAS_WORKDIR" python3 scripts/oras_distribution.py pull \
  --reference "$ref" --destination "$ORAS_WORKDIR/roundtrip" \
  --format rpm --target "$CELL" --architecture "$ARCH" --identity "$identity"
diff -qr repo "$ORAS_WORKDIR/roundtrip"
bash scripts/verify-native-rpm-repository.sh "$ORAS_WORKDIR/roundtrip" "$ARCH"
tag_absent
oras tag "$ref" "$CELL"
[[ "$(oras manifest fetch --descriptor "${image}:${CELL}" | jq -er '.digest')" = "$(cat candidate.digest)" ]]
printf 'ref=%s\ndigest=%s\n' "$ref" "$(cat candidate.digest)" >> "$GITHUB_OUTPUT"
printf '{"reference":"%s","cell":"%s","source":"%s","packages":%s,"state":"seeded"}\n' \
  "$ref" "$CELL" "$SOURCE_URL" "$(find repo -name '*.rpm' | wc -l)" > publication-receipt.json
