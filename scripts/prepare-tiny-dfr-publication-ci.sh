#!/usr/bin/env bash
# Authenticate captured inputs and stage immutable release assets for review.
# No release mutation or active recipe enablement occurs here.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${GITHUB_REPOSITORY:-}" == tuna-os/tunaos-packages ]]
REPO=tuna-os/tunaos-packages
RUN="${PRODUCER_RUN:?PRODUCER_RUN must identify a successful source-inputs run}"
[[ "$RUN" =~ ^[0-9]+$ ]]
OUT="$PWD/.factory/tiny-dfr-publication"
mkdir -p "$OUT"
gh api "repos/${REPO}/actions/runs/${RUN}" > "$OUT/producer-run.json"
jq -e --arg run "$RUN" --arg repo "$REPO" '
  (.id | tostring) == $run and
  .head_repository.full_name == $repo and .conclusion == "success" and
  .event == "workflow_dispatch" and .path == ".github/workflows/tiny-dfr-source-inputs.yml"
' "$OUT/producer-run.json"
SHA="$(jq -er .head_sha "$OUT/producer-run.json")"
RUN_ATTEMPT="$(jq -er .run_attempt "$OUT/producer-run.json")"
[[ "$SHA" =~ ^[0-9a-f]{40}$ && "$RUN_ATTEMPT" =~ ^[1-9][0-9]*$ ]]
gh run download "$RUN" --repo "$REPO" --name "tiny-dfr-inputs-${RUN}-${RUN_ATTEMPT}" --dir "$OUT/assets"
gh attestation verify "$OUT/assets/input-contract.json" --repo "$REPO" \
	--signer-workflow "${REPO}/.github/workflows/tiny-dfr-source-inputs.yml" \
	--source-digest "$SHA" --format json > "$OUT/attestation-verification.json"
# The capture runs on the current Tumbleweed snapshot, so its base image and
# toolchain facts change between runs, and so do the bytes that toolchain
# generates (the vendor archive and cargo metadata). They are recorded in
# environment-drift.json; every other receipt field must match the review.
python3 - "$OUT/assets" "$RUN" "$RUN_ATTEMPT" "$SHA" "$OUT/environment-drift.json" <<'PY'
import hashlib, json, pathlib, sys
RECORDED = [('base', key) for key in ('repository', 'childDigest', 'configDigest')] + [
    ('artifacts', name, key) for name in (
        'native-rpm-inventory.tsv', 'native-repositories.txt', 'rustc.txt', 'cargo.txt',
        'gcc.txt', 'native-optflags.txt', 'native-library-versions.txt',
        'tiny-dfr-vendor.tar.gz', 'cargo-metadata.json')
    for key in ('sha256', 'size')]

def leaves(value, path=()):
    if isinstance(value, dict) and value:
        return {k: v for key, item in value.items() for k, v in leaves(item, (*path, key)).items()}
    return {path: value}

p = pathlib.Path(sys.argv[1])
receipt = json.loads((p / 'input-contract.json').read_text())
expected = json.loads(pathlib.Path('packaging/tiny-dfr/input-contract.json').read_text())
expected['producer']['runId'] = int(sys.argv[2])
expected['producer']['runAttempt'] = int(sys.argv[3])
expected['producer']['sourceRevision'] = sys.argv[4]
want, got = leaves(expected), leaves(receipt)
drift = {}
for path in RECORDED:
    old, new = want.get(path), got.get(path)
    drift['.'.join(path)] = {'expected': old, 'captured': new, 'changed': old != new}
    # A recorded field may change value, but it may not appear or disappear.
    if path in want and path in got:
        parent = expected
        for key in path[:-1]:
            parent = parent[key]
        parent[path[-1]] = new
pathlib.Path(sys.argv[5]).write_text(json.dumps(drift, indent=2) + '\n')
if receipt != expected:
    want = leaves(expected)
    for path in sorted(want.keys() | got.keys()):
        old, new = (json.dumps(side[path]) if path in side else '(absent)' for side in (want, got))
        if old != new:
            print(f"{'.'.join(path)}: expected {old}, captured {new}", file=sys.stderr)
    raise SystemExit('captured receipt differs from the pinned fields of the reviewed contract')
for name, record in receipt['artifacts'].items():
    if pathlib.PurePath(name).name != name:
        raise SystemExit('unsafe artifact path')
    artifact = p / name
    if artifact.is_symlink() or not artifact.is_file():
        raise SystemExit('missing or symlink source artifact: ' + name)
    data = artifact.read_bytes()
    if len(data) != record['size'] or hashlib.sha256(data).hexdigest() != record['sha256']:
        raise SystemExit('source artifact digest/size mismatch: ' + name)
if receipt['readiness'] is not False or receipt['target']['cpuCompatibilityVerified'] is not False:
    raise SystemExit('source inputs cannot assert package or CPU readiness')
print('Authenticated source inputs only; publication and recipe enablement remain pending.')
PY
# The vendor archive's bytes are not pinned, so check its content against the
# pinned Cargo.lock. The release job publishes only the digest exposed here.
python3 scripts/verify-tiny-dfr-vendor.py "$OUT/assets/tiny-dfr-vendor.tar.gz" \
	"$OUT/assets/Cargo.lock" "$OUT/assets/vendor-config.toml"
VENDOR_SHA256="$(sha256sum "$OUT/assets/tiny-dfr-vendor.tar.gz" | cut -d' ' -f1)"
echo "Verified vendor archive SHA-256: $VENDOR_SHA256"
printf 'vendor_sha256=%s\n' "$VENDOR_SHA256" >> "${GITHUB_OUTPUT:?}"
cp packaging/tiny-dfr/package.yaml "$OUT/package.yaml.pending"
printf '%s\n' 'tiny-dfr-vendor-6267754535c16bd2c1006b946aa032561d8432b3' > "$OUT/proposed-release-tag.txt"
