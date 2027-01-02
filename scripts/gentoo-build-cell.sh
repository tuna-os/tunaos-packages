#!/usr/bin/env bash
# Build one Tideforge recipe into a gpkg INSIDE the gentoo target's stage3.
# Called by run-package-factory-cell.sh (the gpkg branch) with:
#
#   /work/overlay    the overlay `tideforge.py render --target gentoo` wrote;
#                    the Manifest is generated here
#   /work/distfiles  the recipe's sources, sha256-verified by the fetch and
#                    named as the ebuild's SRC_URI renames them
#   /work/artifacts  where the built gpkg lands
#
# and ATOM=<category>/<name>, the one package the overlay carries, or
# ATOMS="<atom> <atom> ..." for a wave (#1253): several recipes rendered into
# the same overlay that depend on each other (COSMIC). Portage orders the
# wave, and a member's dependencies on another member are met by the gpkg
# just built into /work/binpkgs, not from any binhost.
set -euo pipefail

read -r -a atoms <<<"${ATOMS:-${ATOM:?ATOM or ATOMS}}"
jobs=$(nproc)

# A signature-verified ::gentoo snapshot (emerge-webrsync checks it against
# the release keys the stage3 ships). The stage3 carries no tree.
emerge-webrsync --quiet

# The ipc/network/pid sandboxes need namespaces an unprivileged container
# does not grant (guppy's Containerfile.gentoo turns them off too). Gentoo's
# official binhost is already in the stage3's binrepos.conf, with
# verify-signature = true, and supplies the prebuilt dependencies.
cat >> /etc/portage/make.conf <<EOF
FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox"
MAKEOPTS="-j${jobs}"
EOF

mkdir -p /etc/portage/repos.conf
cat > /etc/portage/repos.conf/tunaos.conf <<'EOF'
[tunaos]
location = /work/overlay
EOF

# Custom overlay categories (cosmic-base, ...) are not in ::gentoo's
# profiles/categories; without them Portage cannot load the ebuild metadata.
mkdir -p /work/overlay/profiles /etc/portage
printf '%s\n' "${atoms[@]%%/*}" >> /work/overlay/profiles/categories && sort -u -o /work/overlay/profiles/categories /work/overlay/profiles/categories
printf '%s\n' "${atoms[@]%%/*}" | sort -u >> /etc/portage/categories

# On failure, record the cause in /work/failure.log (the caller turns it into
# an annotation); the tail of the job log only shows post-job cleanup.
# fail_step <step> [captured-output-file]: a non-empty file wins, else the
# newest build.log, else a short message.
fail_step() {
  local step=$1 out=${2:-} log
  if [[ -n $out && -s $out ]]; then
    tail -n 200 "$out" | tee /work/failure.log >&2
    exit 1
  fi
  log=$(find /var/tmp/portage -name build.log ${marker:+-newer "$marker"} -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -n 1 | cut -d' ' -f2- || true)
  if [[ -n $log ]]; then
    tail -n 200 "$log" | tee /work/failure.log >&2
  else
    echo "gentoo-build-cell: emerge ${step} failed for ${atoms[*]} (no build.log)" | tee /work/failure.log >&2
  fi
  exit 1
}

# Portage verifies every distfile against the Manifest before unpacking, and
# writes it from the files it is given: these are the bytes the recipe's
# sha256 already pinned, so the BLAKE2B/SHA512 lines describe the same
# archives.
for atom in "${atoms[@]}"; do
  mapfile -t ebuild_paths < <(find "/work/overlay/${atom}" -name '*.ebuild' 2>/dev/null | sort)
  if ((${#ebuild_paths[@]} == 0)); then
    echo "gentoo-build-cell: no ebuild rendered for ${atom}" >&2
    exit 1
  fi
  for ebuild_path in "${ebuild_paths[@]}"; do
    manifest_out=$(mktemp)
    if ! DISTDIR=/work/distfiles ebuild "$ebuild_path" manifest >"$manifest_out" 2>&1; then
      cat "$manifest_out" >&2
      fail_step manifest "$manifest_out"
    fi
    rm -f "$manifest_out"
  done
done
targets=("${atoms[@]/%/::tunaos}")

# Dependencies first, from the binhost where it has a build for the
# profile's USE and from source where it does not (gtk4-layer-shell, for
# one). Keep respect-use enabled, like guppy's desktop stage (its base
# bootstrap alone disables it): otherwise this stage3 takes abi_x86_32 and
# elogind builds that cannot resolve against the installed systemd world.
# Portage's own error (a masked atom, a USE conflict) goes to stdout/stderr, and
# a failed resolution writes no build.log, so keep the output for fail_step.
onlydeps_out=$(mktemp)
if ! emerge --quiet-build --getbinpkg --jobs="$jobs" \
  --load-average="$jobs" --onlydeps --with-bdeps=y "${targets[@]}" 2>&1 | tee "$onlydeps_out"; then
  if [[ -n $(find /var/tmp/portage -name build.log -print -quit 2>/dev/null) ]]; then
    rm -f "$onlydeps_out"
    fail_step onlydeps
  fi
  fail_step onlydeps "$onlydeps_out"
fi
rm -f "$onlydeps_out"

# The package itself, from source and only into /work/binpkgs: --getbinpkg=n
# and --usepkg=n keep a binary of the same name from substituting for the
# build under test.
mkdir -p /work/binpkgs
# Only a build.log written by this emerge counts as its failure cause.
marker=$(mktemp)
if ! DISTDIR=/work/distfiles PKGDIR=/work/binpkgs emerge --quiet-build=n --oneshot \
  --getbinpkg=n --usepkg=n --buildpkg "${targets[@]}"; then
  fail_step buildpkg
fi

find /work/binpkgs -name '*.gpkg.tar' -exec cp -t /work/artifacts {} +
# Portage ignores SOURCE_DATE_EPOCH and stamps the clock into every gpkg, so
# without this no two builds of one ebuild ship the same bytes (#1186).
python3 /scripts/normalize-gpkg.py /work/artifacts/*.gpkg.tar
