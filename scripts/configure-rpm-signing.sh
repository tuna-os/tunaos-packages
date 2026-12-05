#!/usr/bin/env bash
# Write ~/.rpmmacros so rpmsign signs with the imported key: the one copy of
# the signing macros every workflow uses.
#
# Usage: configure-rpm-signing.sh <gpg key id>
#
# rpm's own %__gpg_sign_cmd is used, never a hand-written one. The copies
# the workflows carried had a literal "gpg" argv[0] that rpm 4.18 tolerated
# and rpm 6.0.1 (ubuntu-latest, 26.04) passes to gpg as an argument: ORAS
# bootstrap run 47061767077 logged "gpg: Note: '--batch' is not considered
# an option" for every RPM and signed none. Extra flags belong in
# %_gpg_sign_cmd_extra_args, which both rpm versions append.
set -euo pipefail
key="${1:?gpg key id}"
[[ "$key" =~ ^[0-9A-Fa-f]{8,40}$ ]] || {
	echo "configure-rpm-signing.sh: not a key id: ${key}" >&2
	exit 1
}
cat >"${HOME}/.rpmmacros" <<MACROS
%_signature gpg
%_gpg_name ${key}
%_gpg_sign_cmd_extra_args --batch --use-agent
MACROS
