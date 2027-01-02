#!/usr/bin/env bash
# Verify one unified matrix row. Package-format mechanics live here; session
# requirements remain recipe/queue data and are invoked through their gates.
set -eEuo pipefail

out=${OUT_DIR:-"$PWD/.factory/${CELL_ID:?}"}
artifacts="$out/artifacts"
test -d "$artifacts"

# The target's runtime repo set (#446): the clean-install verify must resolve
# against the same repos a produced image enables (for el10: crb + epel, per
# tunaOS build_scripts/10-base-packages.sh), or real-world-installable
# packages fail the gate on deps the image serves fine — run 32382594650
# failed every cosmic el10 cell on EPEL-served gnome-icon-theme/libdav1d.so.7.
# Empty for targets that declare none; only the dnf paths consume it today.
system_repos="$(python3 scripts/factory_contract.py field "${TARGET:-}" verification system_repositories --join --allow-missing)"

# The target contract's `published_index` (served read URL, distinct from
# `r2_path`) is added as a lower-priority repo so the local cell artifacts win
# and the published repo only fills in deps. Space-separated: an arch may
# declare several indexes (#467). URLs never contain whitespace, so
# word-splitting in the container is safe.
#
# Resolved ONCE above BOTH the engine branch and the format case. It was
# assigned below the build-chain branch, so build-chain cells got no published
# repo at all -- which is why xfce-el10 could not resolve the greetd that this
# factory builds and serves at rpm/el10/{arch} (#482). It had already been
# hoisted once, past the rpm branch, for the same reason on deb.
published_index="$(python3 scripts/published_index.py "$TARGET" "${ARCHITECTURE:-}" --join)"
# repo.tunaos.org is gone: read the published indexes from GHCR through the
# local shim (docs/R2-GHCR-MIGRATION.md). The containers below that read them
# run with --network host to reach it.
published_index="$(bash "$(dirname "${BASH_SOURCE[0]}")/ghcr-repo-shim.sh" map "$published_index")"

if [[ ${ENGINE:?} == build-chain ]]; then
  mapfile -d '' rpms < <(find "$artifacts" -type f -name '*.rpm' ! -name '*.src.rpm' -print0)
  ((${#rpms[@]} > 0)) || { echo "native queue produced no RPMs" >&2; exit 1; }
  docker run --rm --entrypoint /bin/bash --volume "$artifacts:/artifacts:ro" \
    --volume "$PWD/scripts:/scripts:ro" "${IMAGE:?}" \
    /scripts/lint-generated-rpm.sh /artifacts
  docker run --rm --network host --entrypoint /bin/bash \
    --env TARGET="${TARGET:?}" --env SYSTEM_REPOS="$system_repos" \
    --env PUBLISHED_INDEX="$published_index" \
    --volume "$artifacts:/artifacts:ro" "${IMAGE:?}" -lc '
    set -euo pipefail
    for sysrepo in ${SYSTEM_REPOS:-}; do
      case $sysrepo in
        epel) dnf -y install epel-release ;;
        *) dnf -y install "dnf-command(config-manager)"
           dnf config-manager --set-enabled "$sysrepo" ;;
      esac
    done
    dnf -y install createrepo_c
    mkdir /factory-repo
    find /artifacts -maxdepth 1 -type f -name "*.rpm" ! -name "*.src.rpm" -exec cp -t /factory-repo {} +
    createrepo_c /factory-repo
    # Same shape as the tideforge branch: priority 50 so the local cell
    # artifacts (priority 1) always win and the published repo only fills in
    # dependencies this chain does not build itself.
    published_args=()
    published_n=0
    for published_url in ${PUBLISHED_INDEX:-}; do
      published_args+=(--repofrompath "tunaos${published_n},${published_url}"
                       "--setopt=tunaos${published_n}.priority=50"
                       --enablerepo="tunaos${published_n}")
      published_n=$((published_n + 1))
    done
    # Only the NEWEST BUILD OF EACH SOURCE. Installing by name alone was not
    # enough, and the residue is instructive: a subpackage that exists ONLY in
    # the superseded bootstrap build has its own newest version in that older
    # build, and drags in an exact `= EVR` dependency on a sibling whose
    # newest is the newer one:
    #
    #   cannot install both gobject-introspection-debuginfo-1.86.0-2 and
    #   -1 from factory
    #     - gobject-introspection-devel-debuginfo-1.86.0-1 requires
    #       gobject-introspection-debuginfo(aarch-64) = 1.86.0-1.el10
    #
    # gobject-introspection-devel-debuginfo is produced by the bootstrap pass
    # and not by the full one, so "newest by name" picks a package the chain
    # never meant to ship. "Newest by SOURCE" is the right unit: it is exactly
    # what the chain intends to ship, and the bootstrap pass drops out whole
    # rather than leaving orphan subpackages behind.
    #
    # sort -V rather than the rpm library comparison, because the container is
    # the target image and may carry dnf5 without python3-rpm. Adequate HERE
    # and not in general: the two builds come from one chain run of one recipe
    # and differ only in RELEASE (2.88.0-1 vs 2.88.0-4, 1.86.0-1 vs -2), which
    # sort -V orders correctly. It implements neither epochs nor the rpm tilde
    # rule, so this must not be lifted somewhere those can occur.
    #
    # No apostrophes anywhere in this block: it lives inside a single-quoted
    # bash -lc string, and one would end the string mid-script.
    declare -A newest_srpm
    while IFS="|" read -r srpm pkgname; do
      [ -n "$srpm" ] || continue
      base=${srpm%-*-*.src.rpm}
      cur=${newest_srpm[$base]:-}
      if [ -z "$cur" ] || [ "$(printf "%s\n%s\n" "$cur" "$srpm" | sort -V | tail -1)" = "$srpm" ]; then
        newest_srpm[$base]=$srpm
      fi
    done < <(rpm -qp --qf "%{SOURCERPM}|%{NAME}\n" /factory-repo/*.rpm 2>/dev/null)
    mapfile -t names < <(
      rpm -qp --qf "%{SOURCERPM}|%{NAME}\n" /factory-repo/*.rpm 2>/dev/null |
        while IFS="|" read -r srpm pkgname; do
          [ -n "$srpm" ] || continue
          base=${srpm%-*-*.src.rpm}
          [ "${newest_srpm[$base]:-}" = "$srpm" ] && printf "%s\n" "$pkgname"
        done | sort -u
    )
    echo "==> verifying ${#names[@]} package name(s) from the newest build of each source"
    # Install by NAME, not by file path. A build-chain tier list may build the
    # same recipe twice on purpose -- gnome51 has glib2-bootstrap at tier 2 and
    # glib2-full at tier 6, both src/gnome-51/glib2, and the same for
    # gobject-introspection at tiers 5 and 7 -- so /artifacts holds two EVRs of
    # those names. Passing every FILE asked dnf to install both at once, which
    # is unsatisfiable by construction:
    #
    #   cannot install both glib2-2.88.0-4.el10.aarch64 from @commandline
    #   and glib2-2.88.0-1.el10.aarch64 from @commandline
    #
    # By name, dnf resolves each to the newest EVR in the factory repo, which
    # is the build the chain means to ship; the superseded bootstrap pass is
    # scaffolding. rpm -q and rpm -V below still cover every name, so nothing
    # goes unchecked. factory.priority=1 keeps these ahead of the published
    # repo at priority 50.
    # ${a[@]+"${a[@]}"} and not "${a[@]}": under `set -u` an empty array
    # expansion is an unbound-variable error on bash < 4.4.
    dnf -y install --nogpgcheck --repofrompath factory,file:///factory-repo \
      --setopt=factory.priority=1 --enablerepo=factory \
      ${published_args[@]+"${published_args[@]}"} \
      "${names[@]}"
    rpm -q "${names[@]}"
    # rpm -V, minus two classes of difference a THROWAWAY CONTAINER reports by
    # construction rather than because a package is wrong. Both took all four
    # gnome cells red in run 32646102181 AFTER a clean build, a clean lint and
    # a clean install:
    #
    #   .....UG..    /var/lib/avahi-autoipd
    #   .M.......  g /var/lib/selinux/minimum/active/policy.linked
    #
    # GHOST FILES (the `g` in the second column). A %%ghost path is one rpm
    # knows the name of but ships no content for -- it is created at runtime
    # by a scriptlet, and the attributes in the header are placeholders.
    # selinux-policy declares its .linked files that way and semodule builds
    # them. Comparing a placeholder against what a scriptlet produced is not
    # a measurement of anything.
    #
    # OWNERSHIP. A service account like avahi-autoipd is created by sysusers
    # at install time; a container without systemd running does not get one,
    # so rpm falls back to root and then reports U and G as differing. That
    # is a fact about the verification environment.
    #
    # What is deliberately still checked: digest, size, mode, link target,
    # capabilities. Those catch a corrupt or mis-packaged payload, which is
    # what this step is for. Note also what rpm -V CANNOT tell us here -- it
    # compares the installed tree against the header rpm itself just wrote,
    # so a wrong owner or mode in the spec would agree with itself and pass.
    # Ownership policy is verified where it takes effect, in the image build,
    # not in a container that discards itself a second later.
    rpm -V --nouser --nogroup "${names[@]}" > /tmp/rpm-verify.out 2>&1 || true
    grep -vE "^[.?SM5DLUGTPa]{8,9} +g " /tmp/rpm-verify.out > /tmp/rpm-verify.real || true
    if [ -s /tmp/rpm-verify.real ]; then
      echo "==> rpm -V reported differences outside the excluded classes:" >&2
      cat /tmp/rpm-verify.real >&2
      exit 1
    fi
    echo "==> rpm -V clean across ${#names[@]} package name(s)"
  '
  exit 0
fi

recipe=${RECIPE:?}
if python3 - "$recipe" <<'PY'
import pathlib, sys, yaml
recipe = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text()) or {}
raise SystemExit(0 if recipe.get("verify") else 1)
PY
then
  python3 scripts/tideforge.py verify "$recipe" --target "${TARGET:?}" --field smoke > "$out/smoke.sh"
  install_name=$(python3 scripts/tideforge.py verify "$recipe" --target "$TARGET" --field install_name)
else
  printf 'true\n' > "$out/smoke.sh"
  install_name=$(python3 - "$recipe" <<'PY'
import pathlib, sys, yaml
recipe = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text()) or {}
print(recipe.get("name") or pathlib.Path(sys.argv[1]).parent.name)
PY
)
fi
deferred_runtime_dependencies=""
if [[ ${FORMAT:-} == deb && -n ${RECIPE:-} ]]; then
  deferred_runtime_dependencies=$(
    python3 scripts/tideforge.py verify "$recipe" --target "$TARGET" \
      --field deferred_runtime_dependencies
  )
fi

# Opt-in semantic artifact contract (#944): when the recipe declares
# `verify.artifact`, check the BUILT archives before any install runs. It reads
# archive metadata only; the native install smoke below stays authoritative.
if python3 - "$recipe" <<'PY'
import pathlib, sys, yaml
recipe = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text()) or {}
raise SystemExit(0 if (recipe.get("verify") or {}).get("artifact") else 1)
PY
then
  shopt -s nullglob
  # The contract describes the main package. Debug-symbol and source archives
  # are separate build products that deliberately omit the declared paths, and
  # the reader parses only RPM and DEB, so gpkg and pkg.tar.* cells have
  # nothing it can check (their install smoke below stays authoritative).
  contract_archives=()
  for archive in "$artifacts"/*.rpm "$artifacts"/*.deb; do
    [ -e "$archive" ] || continue
    case "${archive##*/}" in
      *.src.rpm | *-dbgsym_*.deb | *-debuginfo-*.rpm | *-debugsource-*.rpm) continue ;;
    esac
    contract_archives+=("$archive")
  done
  shopt -u nullglob
  case "${FORMAT:-}" in
    gpkg | pkg.tar.zst)
      echo "==> verify.artifact: the contract reader parses RPM/DEB only; skipped for ${FORMAT} cell"
      contract_archives=()
      ;;
    *)
      if [ "${#contract_archives[@]}" -eq 0 ]; then
        echo "verify.artifact is declared but no main .rpm/.deb was built in $artifacts" >&2
        exit 1
      fi
      ;;
  esac
  if [ "${#contract_archives[@]}" -gt 0 ]; then
    python3 scripts/artifact_contract.py --target "${TARGET:?}" "$recipe" "${contract_archives[@]}"
  fi
fi

# Cross-cell dependency resolution (#440): a clean-install verify of a package
# whose runtime deps are themselves in the gap (e.g. niri needs libseat) can
# only resolve them from the PUBLISHED factory repo, built by earlier waves.
# The target contract's `published_index` (served read URL, distinct from
# `r2_path`) is added as a lower-priority repo so the local cell artifacts win
# and the published repo only fills in deps. Space-separated: an arch may
# declare several indexes (#467) — el10 x86_64 has the tideforge mirror and the
# xfce build-chain prefix. URLs never contain whitespace, so word-splitting in
# the container is safe.
#
case ${FORMAT:?} in
  rpm)
    docker run --rm --entrypoint /bin/bash --volume "$artifacts:/artifacts:ro" \
      --volume "$PWD/scripts:/scripts:ro" "${IMAGE:?}" \
      /scripts/lint-generated-rpm.sh /artifacts
    # ci.alma_candidate: Alma has no published index, so build the siblings
    # this package needs at runtime into a repository signed for this run.
    candidate_args=()
    if [[ $TARGET == alma10 || $TARGET == alma10-kitten ]]; then
      candidate_repo=$(bash scripts/build-alma-cell-candidate.sh "$recipe" "$out/alma-candidate")
      if [[ -n $candidate_repo ]]; then
        candidate_args=(--volume "$candidate_repo:/candidate-repo:ro"
                        --env TUNAOS_CANDIDATE_REPO=/candidate-repo)
      fi
    fi
    docker run --rm --network host --entrypoint /bin/bash --env INSTALL_NAME="$install_name" \
      --env PUBLISHED_INDEX="$published_index" --env SYSTEM_REPOS="$system_repos" \
      ${candidate_args[@]+"${candidate_args[@]}"} \
      --volume "$artifacts:/artifacts:ro" --volume "$out/smoke.sh:/smoke.sh:ro" \
      --volume "$PWD/public.gpg:/keys/tunaos-public.gpg:ro" \
      --volume "$PWD/scripts:/scripts:ro" "${IMAGE:?}" -lc '
        set -euo pipefail
        mkdir /factory-repo
        cp /artifacts/*.rpm /factory-repo/
        # ci.peers: unpublished siblings this cell built and resolved against.
        if [ -d /artifacts/peers ]; then
          # A glob, because the Tumbleweed image has no find.
          cp -t /factory-repo /artifacts/peers/*/*.rpm
        fi
        if command -v zypper >/dev/null; then
          bash /scripts/zypper-refresh-with-retry.sh
          zypper --non-interactive dup --no-allow-vendor-change
          zypper --non-interactive install createrepo_c
          createrepo_c /factory-repo
          zypper --non-interactive addrepo --no-gpgcheck --priority 1 file:///factory-repo tideforge
          # Only the committed key is trusted for the published index:
          # strict checking refuses unsigned or foreign metadata and packages.
          rpm --import /keys/tunaos-public.gpg
          export ZYPPER_GPG_AUTO_IMPORT=0
          published_n=0
          for published_url in ${PUBLISHED_INDEX:-}; do
            zypper --non-interactive addrepo --gpgcheck-strict --priority 50 \
              "$published_url" "tunaos-published-${published_n}"
            published_n=$((published_n + 1))
          done
          bash /scripts/zypper-refresh-with-retry.sh
          zypper --non-interactive install "$INSTALL_NAME"
        else
          for sysrepo in ${SYSTEM_REPOS:-}; do
            case $sysrepo in
              epel) dnf -y install epel-release ;;
              *) dnf -y install "dnf-command(config-manager)"
                 dnf config-manager --set-enabled "$sysrepo" ;;
            esac
          done
          dnf -y install createrepo_c
          createrepo_c /factory-repo
          published_args=()
          published_n=0
          for published_url in ${PUBLISHED_INDEX:-}; do
            published_args+=(--repofrompath "tunaos${published_n},${published_url}"
                             "--setopt=tunaos${published_n}.priority=50"
                             --enablerepo="tunaos${published_n}")
            published_n=$((published_n + 1))
          done
          if [ -n "${TUNAOS_CANDIDATE_REPO:-}" ]; then
            # Repo files and not --nogpgcheck, which would switch the
            # signature check off for the candidate too. Only the output this
            # cell just built is unsigned.
            test -s /candidate-repo/candidate-public.gpg
            test -s /candidate-repo/repodata/repomd.xml.asc
            rpm --import /candidate-repo/candidate-public.gpg
            cat > /etc/yum.repos.d/tunaos-cell.repo <<REPO
[tideforge]
name=Output of this cell
baseurl=file:///factory-repo
enabled=1
gpgcheck=0
priority=1
[tunaos-candidate]
name=Siblings built and signed in this run
baseurl=file:///candidate-repo
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=file:///candidate-repo/candidate-public.gpg
priority=50
REPO
            dnf -y install "$INSTALL_NAME"
          else
            # ${a[@]+"${a[@]}"} and not "${a[@]}": under `set -u` an empty
            # array expansion is an unbound-variable error on bash < 4.4, and
            # the probe images are not all bash 5.
            dnf -y install --nogpgcheck --repofrompath tideforge,file:///factory-repo \
              --setopt=tideforge.priority=1 --enablerepo=tideforge \
              ${published_args[@]+"${published_args[@]}"} \
              "$INSTALL_NAME"
          fi
        fi
        rpm -q "$INSTALL_NAME"
        bash /smoke.sh
      '
    ;;
  deb)
    docker run --rm --volume "$artifacts:/artifacts:ro" \
      --volume "$PWD/scripts:/scripts:ro" "${IMAGE:?}" \
      bash /scripts/lint-generated-deb.sh /artifacts
    docker run --rm --network host --env INSTALL_NAME="$install_name" \
      --env DEFERRED_RUNTIME_DEPENDENCIES="$deferred_runtime_dependencies" \
      --env PUBLISHED_INDEX="$published_index" \
      --volume "$artifacts:/artifacts:ro" --volume "$out/smoke.sh:/smoke.sh:ro" \
      --volume "$PWD/public.gpg:/keys/tunaos-public.asc:ro" \
      --volume "$PWD/scripts:/scripts:ro" \
      "${IMAGE:?}" bash -lc '
        set -euo pipefail
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        # ca-certificates BEFORE the HTTPS indexes are added, not after. apt
        # skips an unreachable source with a WARNING and exits 0, so adding
        # them first turns a missing CA bundle into an unexplained missing
        # package a hundred lines later. Same ordering as the build container.
        apt-get install -y --no-install-recommends dpkg-dev pkg-config ca-certificates
        mkdir /repo && cp /artifacts/*.deb /repo/ && cd /repo
        # ci.peers: unpublished siblings this cell built and resolved against.
        if [ -d /artifacts/peers ]; then
          find /artifacts/peers -type f -name "*.deb" -exec cp -t /repo {} +
        fi
        dpkg-scanpackages . /dev/null | gzip -9c > Packages.gz
        printf "deb [trusted=yes] file:/repo ./\n" > /etc/apt/sources.list.d/tideforge.list
        printf "Package: *\nPin: origin \"\"\nPin-Priority: 1001\n" > /etc/apt/preferences.d/tideforge.pref
        # Both RPM branches above already declare the published indexes here;
        # the deb branch did not, so a package whose runtime closure includes a
        # factory-PUBLISHED deb could never be verified. quickshell links
        # libcpptrace.so.1, dpkg-shlibdeps resolved that to libcpptrace-dev,
        # and the install died with "Depends libcpptrace-dev (>= 1.0.4) but
        # none of the choices are installable: [no choices]" -- against a
        # package that is built, published and served.
        #
        # Priority 100 is below apt default 500 and far below the local
        # repo pin of 1001: the published index may only ever FILL A GAP, never
        # outrank the artifact under test or the distro archive.
        published_n=0
        for published_url in ${PUBLISHED_INDEX:-}; do
          printf "deb [signed-by=/keys/tunaos-public.asc] %s ./\n" "$published_url" \
            > "/etc/apt/sources.list.d/tunaos-published-${published_n}.list"
          published_host=$(printf "%s" "$published_url" | sed -E "s#^[a-z]+://([^/]+).*#\\1#")
          printf "Package: *\nPin: origin \"%s\"\nPin-Priority: 100\n" "$published_host" \
            > "/etc/apt/preferences.d/tunaos-published-${published_n}.pref"
          published_n=$((published_n + 1))
        done
        if [ "$published_n" -gt 0 ]; then
          # Retry transient or rate-limited fetches (a parallel wave hits
          # repo.tunaos.org at once): 3 attempts, 10s then 30s apart. Same
          # guard as run-package-factory-cell.sh.
          published_attempt=1
          while :; do
            published_rc=0
            apt-get update > /tmp/apt-update.log 2>&1 || published_rc=$?
            cat /tmp/apt-update.log
            if [ "$published_rc" -eq 0 ] && ! grep -q "Failed to fetch" /tmp/apt-update.log; then
              break
            fi
            [ "$published_attempt" -ge 3 ] && break
            published_wait=10
            [ "$published_attempt" -eq 2 ] && published_wait=30
            echo "WARN: published index fetch failed (attempt $published_attempt/3); retrying in ${published_wait}s" >&2
            sleep "$published_wait"
            published_attempt=$((published_attempt + 1))
          done
          if [ "$published_rc" -ne 0 ] || grep -q "Failed to fetch" /tmp/apt-update.log; then
            echo "ERROR: a declared published index could not be fetched (see below)." >&2
            echo "--- apt errors (/tmp/apt-update.log) ---" >&2
            grep -E "Failed to fetch|Err:|W:|E:|Warning:|Error:" /tmp/apt-update.log >&2 || true
            echo "--- apt version ---" >&2
            apt --version >&2 || true
            rm -f /tmp/probe-summary.log
            for published_url in ${PUBLISHED_INDEX:-}; do
              for probe_file in InRelease Release; do
                echo "--- probe: apt-helper download-file ${published_url%/}/${probe_file} ---" >&2
                rm -f "/tmp/probe-${probe_file}"
                probe_rc=0
                /usr/lib/apt/apt-helper -o Debug::Acquire::https=true -o Debug::Acquire::http=true download-file "${published_url%/}/${probe_file}" "/tmp/probe-${probe_file}" > "/tmp/probe-${probe_file}.log" 2>&1 || probe_rc=$?
                cat "/tmp/probe-${probe_file}.log" >&2 || true
                echo "probe exit status: $probe_rc" >&2
                probe_status=$(grep -E "^HTTP/[0-9.]+ [0-9]{3}" "/tmp/probe-${probe_file}.log" | tail -n 1 | tr -d "\r" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*\$//") || true
                probe_err=$(grep -E "^(Err|E):|Failed to fetch" "/tmp/probe-${probe_file}.log" | tail -n 1 | tr -d "\r" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*\$//") || true
                printf "%s\n" "published-index probe summary: ${published_url%/}/${probe_file} rc=${probe_rc} status=${probe_status:-none} err=${probe_err:-none}" >> /tmp/probe-summary.log
              done
            done
            for published_url in ${PUBLISHED_INDEX:-}; do
              apt_err=$(grep -F "${published_url%/}" /tmp/apt-update.log | grep -E "^(Err|E):|Failed to fetch" | tail -n 1 | tr -d "\r") || true
              printf "%s\n" "published-index apt summary: ${published_url%/} err=${apt_err:-none}" >> /tmp/probe-summary.log
            done
            cat /tmp/probe-summary.log >&2 || true
            exit 1
          fi
        else
          apt-get update > /tmp/apt-update.log 2>&1 || { cat /tmp/apt-update.log >&2; exit 1; }
          cat /tmp/apt-update.log
        fi
        install_rc=0
        apt-get install -y "$INSTALL_NAME" > /tmp/apt-install.log 2>&1 || install_rc=$?
        cat /tmp/apt-install.log
        if [ "$install_rc" -ne 0 ]; then
          if bash /scripts/check-deferred-deb-dependencies.sh \
            /tmp/apt-install.log "${DEFERRED_RUNTIME_DEPENDENCIES:-}" \
            > /tmp/deferred-dependencies.txt; then
            # The publish verifier checks the complete runtime transaction
            # once these same-wave peers are in the served index.
            echo "WARN: verifying the package payload while unpublished queue peers are deferred:"
            cat /tmp/deferred-dependencies.txt
            dpkg --force-depends --install /artifacts/*.deb
          else
            exit "$install_rc"
          fi
        fi
        dpkg-query -W "$INSTALL_NAME"
        bash /smoke.sh
      '
    ;;
  pkg.tar.zst)
    python3 scripts/validate-built-arch-package.py "$recipe" "$out/package-info.txt"
    docker run --rm --user root --env TUNAOS_ARCHITECTURE="${ARCHITECTURE:?}" \
      --volume "$artifacts:/artifacts:ro" \
      --volume "$out/smoke.sh:/smoke.sh:ro" --volume "$PWD/scripts:/scripts:ro" \
      "${IMAGE:?}" bash /scripts/arch-clean-install.sh "$install_name" /artifacts bash /smoke.sh
    ;;
  gpkg)
    # No overlay in the verify image: the package can only arrive as the
    # gpkg this cell built, and every path files.common lists must be on
    # disk afterwards (Portage compresses docs unless the ebuild exempts them).
    # A wave (outputs.gpkg.wave, #1253) installs every member together.
    gentoo=$(python3 - "$recipe" <<'PY'
import json, pathlib, sys
sys.path.insert(0, "scripts")
import tideforge
recipes = [tideforge.load_yaml(path)
           for path in tideforge.gentoo_wave_recipes(pathlib.Path(sys.argv[1]))]
print(json.dumps({"atoms": " ".join(tideforge.gentoo_atom(item) for item in recipes),
                  "files": "\n".join(path.lstrip("/") for item in recipes
                                     for path in item["files"]["common"])}))
PY
)
    docker run --rm --env ATOMS="$(jq -r .atoms <<<"$gentoo")" --env BINHOST=/artifacts \
      --env FILES="$(jq -r .files <<<"$gentoo")" \
      --volume "$artifacts:/artifacts:ro" --volume "$out/smoke.sh:/smoke.sh:ro" \
      --volume "$PWD/scripts:/scripts:ro" "${IMAGE:?}" bash /scripts/gentoo-clean-install.sh
    ;;
  *) echo "unsupported package format: $FORMAT" >&2; exit 2 ;;
esac
