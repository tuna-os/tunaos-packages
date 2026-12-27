#!/usr/bin/env bash
set -euo pipefail

source_root=${1:?usage: apt-version-gap-pins.sh SOURCE_ROOT}
preferences_dir=${APT_PREFERENCES_DIR:-/etc/apt/preferences.d}
declare -A pinned_source_hosts=()
declare -A initialized_sources=()

published_hosts=()
for published_url in ${PUBLISHED_INDEX:-}; do
  host=$(printf "%s" "$published_url" | sed -E 's#^[a-z]+://([^/:]+).*#\1#')
  published_hosts+=("$host")
done
((${#published_hosts[@]} > 0)) || exit 0

versioned_deps=$(
  awk '
    /^Build-Depends:/ {
      in_field = 1
      sub(/^Build-Depends:[[:space:]]*/, "")
      printf "%s", $0
      next
    }
    in_field && /^[^[:space:]]/ { exit }
    in_field {
      sub(/^[[:space:]]+/, "")
      printf " %s", $0
    }
    END { print "" }
  ' "$source_root/debian/control" \
    | tr "," "\n" \
    | sed -nE 's/^[[:space:]]*([a-z0-9][a-z0-9+.-]*)(:[a-z0-9][a-z0-9-]*)?[[:space:]]*\([[:space:]]*(>=|=)[[:space:]]*([^)]*)\).*/\1 \3 \4/p'
)

while read -r package operator required; do
  [ -n "${package:-}" ] || continue
  candidate=$(apt-cache policy "$package" | awk '/Candidate:/ {print $2; exit}')
  [ -n "$candidate" ] && [ "$candidate" != "(none)" ] || continue
  candidate_rc=0
  dpkg --compare-versions "$candidate" "$operator" "$required" || candidate_rc=$?
  if [ "$candidate_rc" -eq 0 ]; then
    continue
  fi
  if [ "$candidate_rc" -ne 1 ]; then
    echo "ERROR: could not compare archive candidate $candidate to $operator $required" >&2
    exit "$candidate_rc"
  fi

  madison_rows=$(apt-cache madison "$package" | awk -F'|' 'NF >= 3 {print $2 "|" $3}')
  while IFS='|' read -r version location; do
    version=$(printf "%s" "$version" | xargs)
    location=$(printf "%s" "$location" | xargs)
    [ -n "$version" ] && [ -n "$location" ] || continue
    index_url=${location%%[[:space:]]*}
    index_host=$(printf "%s" "$index_url" | sed -E 's#^[a-z]+://([^/:]+).*#\1#')
    published=0
    for host in "${published_hosts[@]}"; do
      if [ "$host" = "$index_host" ]; then
        published=1
        break
      fi
    done
    [ "$published" -eq 1 ] || continue
    published_rc=0
    dpkg --compare-versions "$version" "$operator" "$required" || published_rc=$?
    if [ "$published_rc" -eq 1 ]; then
      continue
    fi
    if [ "$published_rc" -ne 0 ]; then
      echo "ERROR: could not compare published version $version to $operator $required" >&2
      exit "$published_rc"
    fi

    package_details=$(apt-cache show "$package=$version")
    source=$(printf "%s\n" "$package_details" \
      | awk -F':[[:space:]]*' '$1 == "Source" { split($2, source, /[[:space:]]+/); print source[1]; exit }')
    [ -n "$source" ] || source=$package
    if [[ ! "$source" =~ ^[a-z0-9][a-z0-9+.-]*$ ]]; then
      echo "ERROR: invalid source package name from apt-cache: $source" >&2
      exit 1
    fi

    key="${source}|${index_host}"
    if [ -z "${pinned_source_hosts[$key]+set}" ]; then
      mkdir -p "$preferences_dir"
      preference="$preferences_dir/tunaos-version-gap-${source}.pref"
      if [ -z "${initialized_sources[$source]+set}" ]; then
        : > "$preference"
        initialized_sources[$source]=1
      fi
      {
        printf "Package: src:%s\n" "$source"
        printf "Pin: origin \"%s\"\n" "$index_host"
        printf "Pin-Priority: 600\n\n"
      } >> "$preference"
      pinned_source_hosts[$key]=1
      printf "Wrote version-gap apt pin: source=%s origin=%s for %s=%s (%s %s)\n" \
        "$source" "$index_host" "$package" "$version" "$operator" "$required"
    fi
  done <<< "$madison_rows"
done <<< "$versioned_deps"
