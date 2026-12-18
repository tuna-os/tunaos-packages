# Sourced by gentoo-clean-install.sh: check that every newline-separated path in
# $1 (relative to ROOT, default /) exists. A path with a glob character passes
# only when it matches at least one entry. Returns non-zero if any is missing.
check_installed_files() {
  local list=$1 root=${ROOT_DIR:-} path missing=0
  while IFS= read -r path; do
    [[ -n $path ]] || continue
    if [[ $path == *[\*\?\[]* ]]; then
      if ! compgen -G "$root/$path" >/dev/null; then
        echo "ERROR: ${atoms[*]:-package} did not install /$path (no glob match)" >&2
        missing=1
      fi
    elif [[ ! -e $root/$path && ! -L $root/$path ]]; then
      echo "ERROR: ${atoms[*]:-package} did not install /$path" >&2
      missing=1
    fi
  done <<<"$list"
  if ((missing)); then
    ls -R "$root/usr/share/icons" "$root/usr/share/applications" 2>&1 | head -100 >&2 || true
    return 1
  fi
}
