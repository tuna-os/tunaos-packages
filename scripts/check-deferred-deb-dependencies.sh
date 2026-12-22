#!/usr/bin/env bash
set -euo pipefail

apt_log=${1:?}
allowlist=${2:-}
[[ -s $apt_log && -n $allowlist ]] || exit 1
allowlist=${allowlist//$'\n'/ }
allowlist=${allowlist//$'\t'/ }

dependency_pattern='^([a-z0-9][a-z0-9+.-]*)([[:space:]]+\([^)]*\))?[[:space:]]+but[[:space:]]+it[[:space:]]+is[[:space:]]+not[[:space:]]+installable$'
apt3_dependency_pattern='^[[:space:]]*[0-9]+\.[[:space:]]+[a-z0-9][a-z0-9+.-]*:[a-z0-9][a-z0-9-]*[[:space:]]+Depends[[:space:]]+([a-z0-9][a-z0-9+.-]*)(:[a-z0-9][a-z0-9-]*)?([[:space:]]+\([^)]*\))?[[:space:]]*$'
apt3_no_choices_pattern='^[[:space:]]+but none of the choices are installable:[[:space:]]*$'
apt3_empty_choices_pattern='^[[:space:]]+\[no choices\][[:space:]]*$'
saw_deferred=false
apt3_report=false
apt3_dependency_count=0
mapfile -t lines < "$apt_log"
for ((i = 0; i < ${#lines[@]}; i++)); do
  line=${lines[i]}
  if [[ $line == "E: Unable to satisfy dependencies. Reached two conflicting decisions:" ]]; then
    [[ $apt3_report == false ]] || exit 1
    apt3_report=true
    continue
  fi
  if [[ $apt3_report == true && $line == *"Depends:"* ]]; then
    exit 1
  elif [[ $line == *"Depends:"* ]]; then
    dependency=${line#*Depends: }
    if [[ $dependency =~ $dependency_pattern ]]; then
      name=${BASH_REMATCH[1]}
      [[ " $allowlist " == *" $name "* ]] || exit 1
      printf '%s\n' "$name"
      saw_deferred=true
    else
      exit 1
    fi
  elif [[ $apt3_report == true && $line =~ $apt3_dependency_pattern ]]; then
    name=${BASH_REMATCH[1]}
    [[ $((i + 2)) -lt ${#lines[@]} ]] || exit 1
    [[ ${lines[i + 1]} =~ $apt3_no_choices_pattern ]] || exit 1
    [[ ${lines[i + 2]} =~ $apt3_empty_choices_pattern ]] || exit 1
    [[ " $allowlist " == *" $name "* ]] || exit 1
    printf '%s\n' "$name"
    saw_deferred=true
    apt3_dependency_count=$((apt3_dependency_count + 1))
    i=$((i + 2))
  elif [[ $apt3_report == true && $line == *" Depends "* ]]; then
    exit 1
  elif [[ $line == E:* && $line != "E: Unable to correct problems, you have held broken packages." ]]; then
    exit 1
  elif [[ $line == Err:* ]]; then
    exit 1
  fi
done

[[ $saw_deferred == true && ($apt3_report == false || $apt3_dependency_count -gt 0) ]]
