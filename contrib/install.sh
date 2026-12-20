#!/usr/bin/env bash
#
# Tuna OS RPM repository, served from GHCR.
#
# repo.tunaos.org is gone. The packages are public GHCR artifacts
# (ghcr.io/tuna-os/tunaos-repo/*). This installs a small local shim that
# serves them to dnf on 127.0.0.1:8735 (docs/R2-GHCR-MIGRATION.md), the
# tuna-os signing key, and the repo file.
#
# Usage:
#   curl -sSL https://raw.githubusercontent.com/tuna-os/tunaos-packages/main/contrib/install.sh | sudo bash
#
# `bash -s -- --shim-only` installs the key and the shim, and no repo file.
#
# Needs python3 3.11 or newer and systemd.

set -euo pipefail

SOURCE="${SOURCE:-https://raw.githubusercontent.com/tuna-os/tunaos-packages/main}"
REPO_URL="http://127.0.0.1:8735"
REPO_NAME="${REPO_NAME:-tuna-os}"
REPO_PATH="${REPO_PATH:-repo/\$releasever/\$basearch}"
KEY_PATH="/etc/pki/rpm-gpg/RPM-GPG-KEY-tunaos"
LIB=/usr/local/lib/tunaos-repo
# The tuna-os RPM signing key. The shim refuses to serve a different one.
KEY_FINGERPRINT="4E5CC9F8B3B521793D95266E629BE6EA45188366"

install_gpg_key() {
    echo "Installing GPG key..."
    install -d /etc/pki/rpm-gpg
    curl -fsSLo "$KEY_PATH.new" "$SOURCE/public.gpg"
    if ! grep -q "^fpr:::::::::${KEY_FINGERPRINT}:" <<<"$(gpg --show-keys --with-colons "$KEY_PATH.new" 2>/dev/null)"; then
        rm -f "$KEY_PATH.new"
        echo "ERROR: $SOURCE/public.gpg is not key $KEY_FINGERPRINT" >&2
        exit 1
    fi
    mv "$KEY_PATH.new" "$KEY_PATH"
    rpm --import "$KEY_PATH"
}

install_shim() {
    echo "Installing the GHCR repository shim..."
    install -d "$LIB/scripts" "$LIB/workers"
    curl -fsSLo "$LIB/scripts/ghcr-repo-shim.py" "$SOURCE/scripts/ghcr-repo-shim.py"
    curl -fsSLo "$LIB/workers/wrangler.toml" "$SOURCE/workers/wrangler.toml"
    curl -fsSLo /etc/systemd/system/tunaos-repo-shim.service "$SOURCE/contrib/tunaos-repo-shim.service"
    chmod -R a+rX "$LIB"
    systemctl daemon-reload
    systemctl enable --now tunaos-repo-shim.service
    for _ in $(seq 1 20); do
        curl -fsS --max-time 2 "$REPO_URL/healthz" >/dev/null 2>&1 && return 0
        sleep 0.5
    done
    echo "ERROR: tunaos-repo-shim.service did not start; see journalctl -u tunaos-repo-shim" >&2
    exit 1
}

install_repo_file() {
    # gpgcheck=1 verifies each RPM against the tuna-os signing key -- every
    # publish pipeline signs its RPMs with `rpmsign --addsign` (#394).
    # repo_gpgcheck=1 verifies repodata/repomd.xml against the detached
    # repomd.xml.asc that every publisher writes (scripts/sign-repomd.sh), so
    # a replayed or altered index is rejected (#509).
    cat > "/etc/yum.repos.d/${REPO_NAME}.repo" << EOF2
[${REPO_NAME}]
name=Tuna OS - \$releasever
baseurl=${REPO_URL}/${REPO_PATH}/
enabled=1
gpgcheck=1
gpgkey=file://${KEY_PATH}
repo_gpgcheck=1
metadata_expire=3600
priority=10
EOF2
    echo "Repository file installed: /etc/yum.repos.d/${REPO_NAME}.repo"
}

verify_installation() {
    echo "Verifying installation..."
    if dnf repolist "$REPO_NAME" >/dev/null 2>&1; then
        echo "Repository enabled successfully!"
        dnf repolist "$REPO_NAME"
    else
        echo "Warning: Repository may not be enabled. Try:"
        echo "  dnf config-manager --enable ${REPO_NAME}"
    fi
}

main() {
    if [ "${1:-}" = --shim-only ]; then
        install_gpg_key
        install_shim
        return 0
    fi
    echo "Installing ${REPO_NAME} repository (served from GHCR on ${REPO_URL})..."
    install_gpg_key
    install_shim
    install_repo_file
    verify_installation
    echo ""
    echo "Installation complete!"
    echo "To install packages from this repository, run:"
    echo "  dnf install <package-name>"
}

main "$@"
