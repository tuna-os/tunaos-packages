#!/usr/bin/env bash
# Add trixie-backports to a build buildroot whose debian/control needs it.
#
# trixie main has Go 1.24 and wayland-protocols 1.44. The DMS stack needs Go
# 1.26 (golang-1.26-go, named by the `go` capability) and quickshell needs
# wayland-protocols >= 1.45. Only those packages are pinned above the archive
# default; every other package still comes from trixie main.
#
# Usage: enable-deb-backports.sh DEBIAN_CONTROL [APT_DIR]
set -euo pipefail

control=${1:?usage: enable-deb-backports.sh DEBIAN_CONTROL [APT_DIR]}
apt_dir=${2:-/etc/apt}
depends=$(<"$control")

packages=()
[[ $depends != *golang-1.26-go* ]] || packages+=(golang-1.26-go golang-1.26-src)
[[ $depends != *'wayland-protocols (>= 1.45)'* ]] || packages+=(wayland-protocols)
((${#packages[@]})) || exit 0

mkdir -p "$apt_dir/sources.list.d" "$apt_dir/preferences.d"
cat > "$apt_dir/sources.list.d/tunaos-backports.sources" <<'SOURCES'
Types: deb
URIs: http://deb.debian.org/debian
Suites: trixie-backports
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp
SOURCES
for package in "${packages[@]}"; do
  printf 'Package: %s\nPin: release n=trixie-backports\nPin-Priority: 600\n\n' "$package"
done > "$apt_dir/preferences.d/tunaos-backports.pref"
