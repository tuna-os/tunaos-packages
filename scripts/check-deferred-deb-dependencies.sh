#!/usr/bin/env bash
set -euo pipefail

apt_log=${1:?}
allowlist=${2:-}
[[ -s $apt_log && -n $allowlist ]] || exit 1
allowlist=${allowlist//$'\n'/ }
allowlist=${allowlist//$'\t'/ }

dependency_pattern='^([a-z0-9][a-z0-9+.-]*)([[:space:]]+\([^)]*\))?[[:space:]]+but[[:space:]]+it[[:space:]]+is[[:space:]]+not[[:space:]]+installable$'
saw_deferred=false
while IFS= read -r line; do
  if [[ $line == *"Depends:"* ]]; then
    dependency=${line#*Depends: }
    if [[ $dependency =~ $dependency_pattern ]]; then
      name=${BASH_REMATCH[1]}
      [[ " $allowlist " == *" $name "* ]] || exit 1
      printf '%s\n' "$name"
      saw_deferred=true
    else
      exit 1
    fi
  elif [[ $line == E:* && $line != "E: Unable to correct problems, you have held broken packages." ]]; then
    exit 1
  elif [[ $line == Err:* ]]; then
    exit 1
  fi
done < "$apt_log"

[[ $saw_deferred == true ]]
