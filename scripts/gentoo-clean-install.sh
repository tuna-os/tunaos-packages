#!/usr/bin/env bash
# Install a gpkg into a clean Gentoo stage3 and run the recipe's checks.
# Runs INSIDE the gentoo target's image, for two callers:
#
#   verify-package-factory-cell.sh  BINHOST=/artifacts, the cell's unsigned
#                                   gpkg, before anything is published
#   publish-tideforge-gentoo.yml    BINHOST=<served URL> with KEY, the signed
#                                   binhost as a guppy image would consume it,
#                                   plus OVERLAY=<served zip>
#
# Either way the stage3 gets nothing else from TunaOS: no overlay while the
# package is installed, so it can only arrive as the binary under test, and
# its dependencies come from ::gentoo and Gentoo's official binhost.
#
# Environment:
#   ATOM      <category>/<name>
#   ATOMS     (wave, #1253) space-separated atoms that depend on each other;
#             used instead of ATOM, each is planned and installed as a binary
#   BINHOST   a directory of *.gpkg.tar, or a binhost URL
#   KEY       (URL binhost) armored public key that signs it; signatures are
#             then REQUIRED for every binary package, Gentoo's included
#   OVERLAY   (optional) zip URL of the overlay, checked after the install
#   FILES     newline-separated paths the package must install
# Then runs /smoke.sh.
set -euo pipefail

read -r -a atoms <<<"${ATOMS:-${ATOM:?ATOM or ATOMS}}"
binhost=${BINHOST:?}

emerge-webrsync --quiet
cat >> /etc/portage/make.conf <<EOF
FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox"
MAKEOPTS="-j$(nproc)"
EOF
mkdir -p /etc/portage
printf '%s\n' "${atoms[@]%%/*}" | sort -u >> /etc/portage/categories

if [[ ! -d $binhost ]]; then
  # The consumer's trust path: getuto seeds /etc/portage/gnupg with Gentoo's
  # release keys under a local ultimately-trusted key; the TunaOS key gets the
  # same local signature and the same trustdb update and permissions getuto
  # applies, because Portage (verifying as an unprivileged user) rejects a
  # good signature from a key it does not trust fully.
  getuto
  gpg --homedir /etc/portage/gnupg --batch --import "${KEY:?a served binhost needs KEY}"
  fingerprint=$(gpg --homedir /etc/portage/gnupg --batch --with-colons --show-keys "$KEY" \
    | awk -F: '/^fpr:/ {print $10; exit}')
  gpg --homedir /etc/portage/gnupg --batch --yes --no-tty \
    --passphrase-file /etc/portage/gnupg/pass --pinentry-mode loopback \
    --quick-lsign-key "$fingerprint"
  gpg --homedir /etc/portage/gnupg --batch --check-trustdb
  chmod ugo+r /etc/portage/gnupg/trustdb.gpg /etc/portage/gnupg/pubring.kbx
  gpgconf --homedir /etc/portage/gnupg --kill all
  cat > /etc/portage/binrepos.conf/tunaos.conf <<EOF
[tunaos]
priority = 10
sync-uri = ${binhost%/}
verify-signature = true
EOF
  # FEATURES is incremental across make.conf lines.
  echo 'FEATURES="binpkg-request-signature"' >> /etc/portage/make.conf
else
  # The cell's own artifacts, as a local PKGDIR with a Packages index.
  pkgdir=$(portageq pkgdir)
  if ((${#atoms[@]} == 1)); then
    mkdir -p "$pkgdir/${atoms[0]}"
    cp "$binhost"/*.gpkg.tar "$pkgdir/${atoms[0]}/"
  else
    # The cell's artifacts are flat; a wave's members belong under their own
    # category/name directories.
    for atom in "${atoms[@]}"; do
      mkdir -p "$pkgdir/$atom"
      compgen -G "$binhost/${atom#*/}-[0-9]*.gpkg.tar" >/dev/null \
        || { echo "ERROR: no gpkg for $atom in $binhost" >&2; exit 1; }
      cp "$binhost/${atom#*/}"-[0-9]*.gpkg.tar "$pkgdir/$atom/"
    done
  fi
  emaint binhost --fix
fi

# The package must come from the binhost, never from a build: nothing here
# carries its ebuild, so a plan that is not a binary merge cannot be honest.
plan=$(emerge --pretend --getbinpkg --usepkg --ignore-built-slot-operator-deps=y "${atoms[@]}")
printf '%s\n' "$plan"
for atom in "${atoms[@]}"; do
  if ! grep -Eq "^\[binary[^]]*\] ${atom}-[0-9]" <<<"$plan"; then
    echo "ERROR: $atom is not planned as a binary merge from the binhost" >&2
    exit 1
  fi
done
emerge --quiet-build --getbinpkg --usepkg --ignore-built-slot-operator-deps=y --jobs="$(nproc)" "${atoms[@]}"

source "$(dirname "${BASH_SOURCE[0]}")/gentoo-files-check.sh"
check_installed_files "${FILES:-}"

bash /smoke.sh

if [[ -n ${OVERLAY:-} ]]; then
  # The served overlay syncs and carries a resolvable ebuild for exactly the
  # version just installed from the binhost.
  mkdir -p /etc/portage/repos.conf
  cat > /etc/portage/repos.conf/tunaos.conf <<EOF
[tunaos]
location = /var/db/repos/tunaos
sync-type = zipfile
sync-uri = ${OVERLAY}
EOF
  # Portage's zipfile sync uses urllib's generic Python user agent (unlike
  # its binpkg downloader). Identify this verifier to the repository edge.
  python3 - <<'PY'
import runpy
import shutil
import sys
import urllib.request

opener = urllib.request.build_opener()
opener.addheaders = [("User-Agent", "TunaOS-Package-Verifier/1.0")]
urllib.request.install_opener(opener)
sys.argv = ["emaint", "sync", "--repo", "tunaos"]
runpy.run_path(shutil.which("emaint"), run_name="__main__")
PY
  for atom in "${atoms[@]}"; do
    installed=$(portageq match / "$atom")
    emerge --pretend --nodeps --usepkg=n --getbinpkg=n "=${installed}::tunaos"
  done
fi
