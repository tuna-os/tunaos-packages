#!/usr/bin/env bash
# Give a cell's buildroot the siblings the cell just built (`ci.peers`).
#
# run-package-factory-cell.sh mounts them on /peers. They outrank every other
# source, because the recipe asked for exactly these builds. Without /peers
# there is nothing to add.
#
# Usage: add-cell-peer-repo.sh deb|rpm    (inside the build container)
set -euo pipefail

peers=/peers
[[ -d $peers ]] || exit 0
repo=/peer-repo
mkdir -p "$repo"

case ${1:?usage: add-cell-peer-repo.sh deb|rpm} in
  deb)
    find "$peers" -type f -name '*.deb' -exec cp -t "$repo" {} +
    (cd "$repo" && dpkg-scanpackages . /dev/null > Packages)
    # Pin the peers' own package names, not "*": apt also counts the installed
    # packages as local, and holding those would block their upgrades.
    names=$(sed -n 's/^Package: //p' "$repo/Packages" | sort -u | tr '\n' ' ')
    [[ -n $names ]] || { echo "add-cell-peer-repo: no .deb under $peers" >&2; exit 1; }
    printf 'deb [trusted=yes] file:%s ./\n' "$repo" > /etc/apt/sources.list.d/tunaos-peers.list
    printf 'Package: %s\nPin: origin ""\nPin-Priority: 1001\n' "${names% }" \
      > /etc/apt/preferences.d/tunaos-peers.pref
    # Only the new source: the caller fetches the others.
    apt-get update -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/tunaos-peers.list \
      -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0
    echo "==> cell peers"
    # shellcheck disable=SC2086  # one argument per package name
    apt-cache policy $names
    ;;
  rpm)
    zypper --non-interactive install createrepo_c
    # A glob, because the Tumbleweed image has no `find`. No match fails the cell.
    cp -t "$repo" "$peers"/*/*.rpm
    createrepo_c "$repo"
    zypper --non-interactive addrepo --no-gpgcheck --priority 1 "file://$repo" tunaos-peers
    bash "$(dirname "${BASH_SOURCE[0]}")/zypper-refresh-with-retry.sh"
    ;;
  *) echo "add-cell-peer-repo: unsupported package format: $1" >&2; exit 2 ;;
esac
