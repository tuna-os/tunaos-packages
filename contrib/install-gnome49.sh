#!/usr/bin/env bash
#
# TunaOS GNOME 49 RPM repository for CentOS Stream 10, served from GHCR.
#
# Usage:
#   curl -sSL https://raw.githubusercontent.com/tuna-os/tunaos-packages/main/contrib/install-gnome49.sh | sudo bash
#
# repo.tunaos.org is gone. contrib/install.sh --shim-only installs the signing
# key (after a fingerprint check) and the local GHCR shim on 127.0.0.1:8735.
set -euo pipefail

SOURCE="${SOURCE:-https://raw.githubusercontent.com/tuna-os/tunaos-packages/main}"
REPO_URL="http://127.0.0.1:8735/gnome49/10-stream-x86_64"
REPO_NAME="tunaos-gnome49"
GPG_KEY_PATH="/etc/pki/rpm-gpg/RPM-GPG-KEY-tunaos"

install_gpg_key() {
    echo "Installing the GPG key and the GHCR repository shim..."
    curl -fsSL "$SOURCE/contrib/install.sh" | SOURCE="$SOURCE" bash -s -- --shim-only
}

install_repo_file() {
    # repo_gpgcheck=0: the gnome49 prefix publishes no repomd.xml.asc.
    # gpgcheck=1 still verifies every RPM against the tuna-os key.
    cat > "/etc/yum.repos.d/${REPO_NAME}.repo" << EOF
[${REPO_NAME}]
name=TunaOS GNOME 49 for CentOS Stream 10
baseurl=${REPO_URL}/
enabled=1
gpgcheck=1
gpgkey=file://${GPG_KEY_PATH}
repo_gpgcheck=0
metadata_expire=3600
priority=10
EOF
    echo "Repository file installed: /etc/yum.repos.d/${REPO_NAME}.repo"
}

verify() {
    echo "Verifying repository..."
    dnf repolist "${REPO_NAME}" 2>/dev/null || true
    echo "Testing package availability..."
    dnf info gdm 2>/dev/null | grep -E "Version|Repo" || echo "gdm not yet available (repo may be empty)"
}

main() {
    echo "Installing TunaOS GNOME 49 repository..."
    install_gpg_key
    install_repo_file
    verify
    echo ""
    echo "Done! Install GNOME 49 with:"
    echo "  dnf install gnome-shell mutter gdm gnome-session gnome49-el10-compat"
}

main "$@"
