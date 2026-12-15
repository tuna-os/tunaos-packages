#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || ! -d "$1" ]]; then
    echo "Usage: $0 <package-directory>" >&2
    exit 2
fi
pkg_dir=$(cd "$1" && pwd)
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/build-chain/sources.sh
source "$script_dir/lib/build-chain/sources.sh"

shopt -s nullglob
specs=("$pkg_dir"/*.spec)
if ((${#specs[@]} == 0)); then
    echo "No RPM spec in $pkg_dir" >&2
    exit 2
fi
scratch=$(mktemp -d)
output=
trap 'rm -rf -- "$scratch"; if [[ -n "$output" ]]; then rm -f -- "$output"; fi' EXIT
output=$(mktemp "$pkg_dir/.sources.XXXXXX")

declare -A hashes=()
for spec in "${specs[@]}"; do
    downloads="$scratch/$(basename "$spec")"
    mkdir "$downloads"
    listing=$(spectool -l "$spec")
    spectool -g -C "$downloads" "$spec"
    while IFS= read -r line; do
        [[ "$line" =~ ^(Source|Patch)[0-9]+:\ (.+)$ ]] || continue
        value="${BASH_REMATCH[2]}"
        name=$(source_filename "$value")
        [[ "$value" == *://* && ! -f "$pkg_dir/$name" ]] || continue
        checksum=$(sha512sum < "$downloads/$name")
        hash=${checksum%% *}
        if [[ -n "${hashes["$name"]:-}" && "${hashes["$name"]}" != "$hash" ]]; then
            echo "Different archives share the filename $name in $pkg_dir" >&2
            exit 1
        fi
        hashes["$name"]="$hash"
    done <<< "$listing"
done

# Preserve other pins: they can belong to lookaside-only inputs or to
# conditional sources that only expand on a different target/architecture.
if [[ -f "$pkg_dir/sources" ]]; then
    while IFS= read -r line || [[ -n "$line" ]]; do
        if [[ "$line" =~ ^SHA512\ \((.+)\)\ =\ [0-9a-f]{128}$ ]]; then
            name="${BASH_REMATCH[1]}"
        elif [[ "$line" =~ ^[0-9a-f]{32}\ \ (.+)$ ]]; then
            name="${BASH_REMATCH[1]}"
        else
            continue
        fi
        if [[ -z "${hashes["$name"]:-}" ]]; then
            printf '%s\n' "$line" >> "$output"
        fi
    done < "$pkg_dir/sources"
fi
for name in "${!hashes[@]}"; do
    printf 'SHA512 (%s) = %s\n' "$name" "${hashes["$name"]}"
done | LC_ALL=C sort >> "$output"
if [[ -s "$output" ]]; then
    mv -- "$output" "$pkg_dir/sources"
elif [[ -f "$pkg_dir/sources" ]]; then
    rm -- "$pkg_dir/sources"
fi
