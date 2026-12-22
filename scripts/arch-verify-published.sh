#!/usr/bin/env bash
# Install a published wave from the SERVED pacman repository on a clean image.
#
# The anti-#179 check for Arch: a repository that was never actually published
# must not sit behind a green workflow.
#
# In a file rather than inline for the reason arch-clean-install.sh documents at
# length: an inline heredoc inside `bash -lc '...'` silently swallowed every
# command after it, and the job still went green because the last command that
# executed had succeeded. No nesting, no heredoc.
set -euo pipefail

: "${URL:?URL is required}"
: "${PACKAGES:?PACKAGES is required}"
: "${REPO_NAME:?REPO_NAME is required}"
: "${PUBLIC_KEY:=/keys/tunaos-public.gpg}"
# Trust the repository's committed public key, including its signing subkey.
# Optional signatures still reject unknown keys when a signature is present.
expected_fingerprint=4E5CC9F8B3B521793D95266E629BE6EA45188366
fingerprint=$(gpg --batch --show-keys --with-colons "$PUBLIC_KEY" | awk -F: '/^fpr:/{print $10; exit}')
[ "$fingerprint" = "$expected_fingerprint" ] || { echo "ERROR: unexpected repository signing key" >&2; exit 1; }
pacman-key --init
pacman-key --add "$PUBLIC_KEY"
pacman-key --lsign-key "$expected_fingerprint"

# Same mirror pin as the build container and the gate's clean-install: on
# 2026-08-18 fastly served a core.db naming a package every pool 404'd, so any
# sync that takes fastly's db resolves packages no mirror still carries. One
# mirror keeps db and pool in step.
policy="$(dirname "$0")/arch-native-policy.sh"
bash "$policy" configure "${TUNAOS_ARCHITECTURE:-$(uname -m)}"
native_repositories=$(bash "$policy" repositories)

# [tunaos] MUST come before [core] and [extra]. pacman resolves `-S <name>` by
# walking the sync repositories in configuration order and taking the FIRST
# that provides the name -- it does not compare versions across them. Listed
# last, every package name that also exists in an official Arch repository
# would be installed FROM Arch, and the packages this wave just published
# would never be exercised.
#
# That is not hypothetical: run 31113235209 built bazaar 0.9.1-1 and then
# reported 0.9.2-1 from `pacman -Q` -- extra's build, not ours. niri, greetd
# and dgop all exist in official repositories too, so this ordering is what
# makes the assertion below a statement about what we published.
{
    echo '[options]'
    echo 'Architecture = auto'
    echo 'SigLevel = Required DatabaseOptional'
    echo
    echo "[${REPO_NAME}]"
    echo 'SigLevel = Required DatabaseOptional'
    echo "Server = ${URL%/}"
    echo
    while IFS= read -r native_repo; do
        printf '[%s]\n' "$native_repo"
        echo 'SigLevel = Required DatabaseOptional'
        echo 'Include = /etc/pacman.d/mirrorlist'
        echo
    done <<< "$native_repositories"
} > /tmp/tunaos-pacman.conf

names=$(echo "$PACKAGES" | tr ',' ' ')
# One full upgrade, never -Sy followed by -S: that is an Arch partial upgrade
# (see arch-clean-install.sh). Run 50907228324 failed on it on aarch64: python
# now depends on openssl-3, which owns the libcrypto.so.3 and libssl.so.3 that
# the image's outdated openssl 3.6 still owned. openssl 4 no longer ships them,
# so upgrading it in the same transaction clears the conflict.
# shellcheck disable=SC2086
pacman --config /tmp/tunaos-pacman.conf -Syu --noconfirm $names
# shellcheck disable=SC2086
pacman -Q $names

# Prove each installed package came from the published repository rather than
# from core/extra, which is the failure run 31113235209 hid.
for pkg in $names; do
  origin=$(pacman --config /tmp/tunaos-pacman.conf -Si "$pkg" | awk -F': ' '/^Repository/{print $2; exit}')
  if [ "$origin" != "$REPO_NAME" ]; then
    echo "ERROR: $pkg resolves to repository '$origin', not '$REPO_NAME'" >&2
    exit 1
  fi
done
echo "verified $(echo "$names" | wc -w) package(s) from $URL"
