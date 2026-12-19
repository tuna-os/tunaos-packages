# shellcheck shell=bash
# Sourced helpers for GitHub Actions workflow commands.

# gh_escape: escape stdin-free argument $1 for a workflow-command message.
gh_escape() {
  local s=$1
  s=${s//'%'/'%25'}
  s=${s//$'\r'/'%0D'}
  s=${s//$'\n'/'%0A'}
  printf '%s' "$s"
}

# gh_report_failure <title> <log-file>: print the last 40 lines of the log as
# one ::error annotation and append the last 200 to $GITHUB_STEP_SUMMARY.
gh_report_failure() {
  local title=$1 log=$2
  [[ -f $log ]] || return 0
  printf '::error title=%s::%s\n' "$(gh_escape "$title")" "$(gh_escape "$(tail -n 40 "$log")")"
  if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
    {
      printf '### %s\n\n```\n' "$title"
      tail -n 200 "$log"
      printf '\n```\n'
    } >>"$GITHUB_STEP_SUMMARY"
  fi
}
