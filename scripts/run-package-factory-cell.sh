#!/usr/bin/env bash
# Build one row emitted by plan-package-factory.py. Family and distro are data;
# this file contains only native package-format adapters.
set -eEuo pipefail

cell_id=${CELL_ID:?}
engine=${ENGINE:?}
target=${TARGET:?}
: "${ARCHITECTURE:?}"
image=${IMAGE:?}
out=${OUT_DIR:-"$PWD/.factory/$cell_id"}
if [[ $out != /* ]]; then
    out="$PWD/$out"
fi
mkdir -p "$out/artifacts"

export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:?}
export TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8

if [[ $engine == build-chain ]]; then
    # PACKAGES: a short list of source package names from the build order
    # (#1252). Resolve all of it first, so a bad name fails before any import.
    named_file=""
    if [[ -n ${PACKAGES:-} ]]; then
      if [[ -n ${TIERS:-} || -n ${CHAIN_PACKAGES_FILE:-} ]]; then
        echo "PACKAGES cannot be combined with TIERS or CHAIN_PACKAGES_FILE" >&2
        exit 2
      fi
      named_file="$out/named-packages.txt"
      named_distgit=$(python3 scripts/resolve-named-packages.py \
        --build-order "${MANIFEST:?}" --packages "$PACKAGES" --target "$target" \
        --paths-file "$named_file")
      # No dist-git name means nothing to import.
      if [[ -n $named_distgit ]]; then
        import_args=()
        while IFS= read -r name; do import_args+=(--package "$name"); done <<< "$named_distgit"
        python3 scripts/import-fedora-distgit.py "${import_args[@]}" \
          --branch rawhide --branches-from "${MANIFEST:?}" \
          --state "$out/import-state.json" \
          --release-bump
      fi
    elif grep -q '^[[:space:]]*distgit:' "${MANIFEST:?}"; then
      tier_args=()
      if [[ -n ${TIERS:-} ]]; then
        IFS=',' read -ra selected_tiers <<< "$TIERS"
        for tier in "${selected_tiers[@]}"; do tier_args+=(--tier "$tier"); done
      fi
      if [[ -n ${CHAIN_PACKAGES_FILE:-} ]]; then
        tier_args+=(--packages-file "$CHAIN_PACKAGES_FILE")
      fi
      python3 scripts/import-fedora-distgit.py \
        --build-order "$MANIFEST" "${tier_args[@]}" \
        --branch rawhide --state "$out/import-state.json" \
        --release-bump
    fi
    # Buildroot manifests ride inside artifacts/ so the action cache and
    # the success artifact both carry them: diffing a red run against the
    # last green one (scripts/diff-buildroots.py) needs the green side to
    # have been kept. createrepo_c indexes *.rpm only and the publishers
    # glob *.rpm, so the subdirectory is invisible to both.
    export BUILDROOT_MANIFESTS="$out/artifacts/buildroots"
    # Same reasoning for the failing side: mock already writes the answer into
    # build.log/root.log, and printing a tail into the job log threw it away
    # (the 51.beta chain failed 25 packages whose errors were then only
    # reachable by tailing a 590KB log). Kept beside the manifests so the
    # cell artifact carries them.
    export FAILURE_LOGS="$out/artifacts/failure-logs"
    args=(--manifest "${MANIFEST:?}" --backend podman --image "$image"
          --mock-config "${MOCK_CONFIG:?}" --local-repo "$out/artifacts"
          --target "$target" --with-checks)
    if [[ -n ${TIERS:-} ]]; then
      args+=(--stream --tiers "$TIERS")
    fi
    # No --stream here: a named list can span layers (nautilus needs the
    # libadwaita built in the same leg), and only the tier loop waits.
    if [[ -n $named_file ]]; then
      args+=(--packages-file "$named_file")
    fi
    # Fan-out shards (build-chain-fanout.yml): each shard builds a disjoint
    # slice of the band's packages, and the served-NVR list keeps every
    # runner from rebuilding what an earlier leg already published. Both
    # unset = the single-runner behavior above, unchanged.
    if [[ -n ${CHAIN_PACKAGES_FILE:-} ]]; then
      args+=(--packages-file "$CHAIN_PACKAGES_FILE")
    fi
    # Not for a named wave: the packages are an explicit rebuild request, so
    # an NVR that is already served must still build (the Qt 6.12 move).
    if [[ -n ${CHAIN_SERVED_NVRS:-} && -z ${PACKAGES:-} ]]; then
      args+=(--served-nvrs "$CHAIN_SERVED_NVRS")
    fi
    # Soft deadline inside the job's hard ceiling (#480, and the 08-19..08-24
    # nightlies dying at 5h59m with everything after the build skipped). The
    # chain finishes its in-flight packages, drains and exits 0, so the
    # validate/checksum/SBOM/attest/upload steps below run on what DID build.
    # 4.5h of building leaves ~90 minutes for the longest in-flight package to
    # finish plus post-processing, inside timeout-minutes: 360.
    export CHAIN_BUDGET_SECONDS=${CHAIN_BUDGET_SECONDS:-16200}
    export CHAIN_DEFERRED_MARKER="$out/chain-deferred"
    rm -f "$CHAIN_DEFERRED_MARKER"
    ./scripts/build-chain.sh "${args[@]}"
    # Tell the workflow this run is partial, so the action cache is NOT
    # written: a deferred chain recorded as a completed ActionResult would
    # make every later run cache-hit on the partial and freeze the chain
    # at it forever. The publish artifact still uploads -- shipping what
    # built is the whole point.
    if [[ -f "$CHAIN_DEFERRED_MARKER" && -n "${GITHUB_OUTPUT:-}" ]]; then
        echo "chain_deferred=true" >> "$GITHUB_OUTPUT"
    fi
    exit 0
fi

[[ $engine == tideforge ]] || { echo "unknown factory engine: $engine" >&2; exit 2; }
recipe=${RECIPE:?}
python3 scripts/tideforge.py validate "$recipe"
python3 scripts/verify-tideforge-source.py "$recipe" --cache-dir "$HOME/.cache/tideforge/sources"

# ci.peers: siblings this recipe needs at a version the published index does
# not serve yet (gala 9 and its users, #1450). Build each one with this same
# script and resolve against it. The packages go below artifacts/, so the
# action cache keeps them for verify, and no publisher ships them: publishers
# take artifacts/*.deb and artifacts/*.rpm. The peer's own cell verifies it.
peers=$(python3 scripts/tideforge.py peers "$recipe" --target "$target")
peer_volume=()
while IFS= read -r peer; do
  [[ -n $peer ]] || continue
  name=$(basename "$(dirname "$peer")")
  peer_volume=(--volume "$out/artifacts/peers:/peers:ro")
  # Complete once renamed: the bounded upstream re-run keeps it.
  [[ ! -d $out/artifacts/peers/$name ]] || continue
  echo "==> building peer $name"
  OUT_DIR="$out/peers/$name" CELL_ID="$cell_id-peer-$name" PACKAGE="$name" RECIPE="$peer" \
    bash "${BASH_SOURCE[0]}" < /dev/null
  mkdir -p "$out/peers/$name.packages" "$out/artifacts/peers"
  find "$out/peers/$name/artifacts" -maxdepth 1 -type f \( -name '*.deb' -o -name '*.rpm' \) \
    -exec cp -t "$out/peers/$name.packages" {} +
  mv "$out/peers/$name.packages" "$out/artifacts/peers/$name"
done <<< "$peers"

case ${FORMAT:?} in
  rpm)
    # Cross-cell BUILD dependency resolution — the build-side twin of #440's
    # verify fix: a package whose BuildRequires are themselves factory
    # products (gtkgreet needs gtk-layer-shell-devel, xfwl4 needs
    # xfconf-devel/libxfce4ui-devel, quickshell needs cpptrace-devel — run
    # 32382594650) can only resolve them from the PUBLISHED factory repo,
    # built by earlier waves. Same manifest field the verify reads; empty
    # (e.g. el10/aarch64, which has no served index yet) adds nothing.
    # Space-separated because an arch may declare several indexes (#467):
    # el10/x86_64 has both the tideforge mirror and the xfce build-chain
    # prefix, and xfwl4's BuildRequires only resolve from the second. URLs
    # never contain whitespace, so word-splitting in the container is safe.
    published_index="$(python3 scripts/published_index.py "$target" "${ARCHITECTURE:-}" --join)"
    # repo.tunaos.org is gone: read it from GHCR through the local shim; the
    # containers that read it run with --network host (docs/R2-GHCR-MIGRATION.md).
    published_index="$(bash "$(dirname "${BASH_SOURCE[0]}")/ghcr-repo-shim.sh" map "$published_index")"
    root="$out/rpm"
    python3 scripts/tideforge.py render "$recipe" --target "$target" --output "$root/rpmbuild/SPECS"
    mkdir -p "$root/rpmbuild"/{BUILD,BUILDROOT,RPMS,SOURCES,SRPMS}
    python3 scripts/fetch-tideforge-sources.py "$recipe" "$root/rpmbuild/SOURCES" \
      --cache-dir "$HOME/.cache/tideforge/sources"
    if [[ $target == opensuse-tumbleweed ]]; then
      docker run --rm --network host --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
        --env TARGET="$target" --env PUBLISHED_INDEX="$published_index" \
        --volume "$PWD/public.gpg:/keys/tunaos-public.gpg:ro" \
        --volume "$PWD/scripts:/scripts:ro" ${peer_volume[@]+"${peer_volume[@]}"} \
        --volume "$root:/work" "$image" bash -lc '
          set -euo pipefail
          # Retried, because download.opensuse.org is a redirector to mirrors
          # that sync at different speeds and one caught mid-snapshot-rotation
          # serves a repomd naming files it does not have yet. See the script.
          bash /scripts/zypper-refresh-with-retry.sh
          # Align the rolling image with its refreshed native snapshot before
          # adding gap-fillers: install alone keeps newer image libraries.
          zypper --non-interactive dup --no-allow-vendor-change
          # Cross-cell BuildRequires resolve from the SERVED factory index —
          # this branch predates the target having one, and the day the
          # first tumbleweed wave was served, niri failed right here on
          # libseat-devel: built, published, resolving, and invisible to the
          # buildroot. Same gap-filler rules as the dnf branch, in zypper
          # terms: priority is INVERTED (higher number = worse), the system
          # repos sit at 99, so 200 keeps every shared name coming from
          # Tumbleweed while factory-only names resolve from here.
          # Only the committed key is trusted for the published index:
          # strict checking refuses unsigned or foreign metadata and packages.
          rpm --import /keys/tunaos-public.gpg
          export ZYPPER_GPG_AUTO_IMPORT=0
          index_n=0
          for published_url in ${PUBLISHED_INDEX:-}; do
            zypper --non-interactive addrepo --gpgcheck-strict --priority 200 \
              "${published_url}" "tunaos-published-${index_n}"
            index_n=$((index_n + 1))
          done
          ((index_n == 0)) || bash /scripts/zypper-refresh-with-retry.sh
          bash /scripts/add-cell-peer-repo.sh rpm
          zypper --non-interactive install rpm-build
          mapfile -t requirements < <(rpmspec -q --buildrequires /work/rpmbuild/SPECS/*.spec)
          ((${#requirements[@]} == 0)) || zypper --non-interactive install "${requirements[@]}"
          rpmbuild -ba --define "_topdir /work/rpmbuild" /work/rpmbuild/SPECS/*.spec
        '
    elif [[ $target == alma10 || $target == alma10-kitten ]]; then
      # A fixed hostname keeps the random container id out of the RPM BUILDHOST
      # header, which would otherwise differ on every rebuild.
      docker run --rm --hostname tunaos-build --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
        --env TARGET="$target" --env ARCHITECTURE="$ARCHITECTURE" --env BUILD_IMAGE="$image" \
        --env PUBLISHED_INDEX="$published_index" \
        --volume "$PWD:/factory:ro" --volume "$PWD/scripts:/scripts:ro" \
        --volume "$root:/work" "$image" bash /scripts/run-alma-rpm.sh
      mkdir -p "$out/artifacts/buildroots"
      cp -a "$root/evidence" "$out/artifacts/buildroots/alma"
    else
      docker run --rm --network host --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
        --env TARGET="$target" --env PUBLISHED_INDEX="$published_index" \
        --volume "$PWD/public.gpg:/keys/tunaos-public.gpg:ro" \
        --volume "$root:/work" "$image" bash -lc '
          set -euo pipefail
          # bootc-derived images (eln-bootc) make /root a symlink to
          # /var/roothome, which does not exist in a plain container. Go and
          # cargo then die creating their caches under $HOME with
          # "mkdir /root: file exists" (PR 1083 danksearch/niri on ELN).
          if [[ -L /root && ! -e /root ]]; then
            mkdir -p "$(readlink -m /root)"
          fi
          dnf -y install rpm-build
          # builddep (and config-manager for el10) is a plugin. dnf4 (el10)
          # gets it from dnf-plugins-core; dnf5 gets it from dnf5-plugins.
          # ELN ships dnf5 only and has no dnf-plugins-core, and the
          # eln-bootc image does not preinstall dnf5-plugins.
          if ! dnf builddep --help >/dev/null 2>&1; then
            if command -v dnf5 >/dev/null 2>&1; then
              dnf -y install dnf5-plugins
            else
              dnf -y install dnf-plugins-core
            fi
          fi
          if [[ "${TARGET:-}" == el10 ]]; then
            dnf -y install epel-release
            dnf config-manager --set-enabled crb
          fi
          # The published index is a GAP-FILLER, never an upgrader: it may
          # resolve only names the system repos lack (gtk-layer-shell-devel,
          # cpptrace-devel - the cross-cell BuildRequires it exists for) and
          # must never displace a base package. Publish runs 32396660104 and
          # 32400889983 both failed when the served repo GNOME-50 glib2
          # 2.87 (whose glib2-devel is a 6.4kB stub with no gir files) beat
          # AppStream full 2.80 by VERSION and starved g-ir-scanner of
          # GObject-2.0.gir - the AGENTS.md ICU repo-poisoning hazard, live.
          # A --setopt priority on a --repofrompath repo does not take
          # effect (run 32400889983 proved it: priority=999 still upgraded
          # glib2 from the repo), so write a real repo file, where
          # priority=999 (worse than the system repos default 99)
          # reliably excludes every name a system repo already carries.
          # One [tunaos-published-N] section per declared index (#467),
          # each with the same gap-filler settings. Appended rather than
          # written once: el10/x86_64 declares two.
          index_n=0
          for published_url in ${PUBLISHED_INDEX:-}; do
            {
              echo "[tunaos-published-${index_n}]"
              echo "name=TunaOS published index ${index_n} (cross-cell gap filler)"
              echo "baseurl=${published_url}"
              echo "enabled=1"
              echo "gpgcheck=1"
              echo "gpgkey=file:///keys/tunaos-public.gpg"
              echo "priority=999"
              # priority cannot stop an OBSOLETER: the served repo retains
              # stale gnome-50 bootstrap builds glib2-2.87.3-1.el10 and
              # glib2-devel-2.87.3-1.el10 (a 6.4kB stub with no pkgconfig or
              # gir payload) whose "Obsoletes: glib2 < 2.87.3" REPLACES the
              # AppStream packages in any transaction regardless of repo
              # priority — publish run 32405815822 failed on exactly this
              # with the priority fix (#454) fully in effect. Later builds
              # (-2, 2.88.0-*) dropped the self-obsolete; only the stale -1
              # pair hijacks. Exclude the family here: a BUILDROOT must
              # never take glib2 from the published repo — the system repos
              # always carry it. Cleaning the stale pair out of the served
              # repo itself is tracked separately (it affects image
              # consumers too).
              echo "excludepkgs=glib2 glib2-devel glib2-static"
            } >> /etc/yum.repos.d/tunaos-published.repo
            index_n=$((index_n + 1))
          done
          dnf -y builddep /work/rpmbuild/SPECS/*.spec
          rpmbuild -ba --define "_topdir /work/rpmbuild" /work/rpmbuild/SPECS/*.spec
        '
    fi
    # Native provider recipes keep bounded test evidence outside BUILD, which
    # rpmbuild may remove after success. Carry it in the existing cell artifact;
    # publishers select package extensions and do not publish this directory.
    if [[ -d "$root/rpmbuild/provider-test-evidence" ]]; then
      mkdir -p "$out/artifacts/provider-tests"
      cp -a "$root/rpmbuild/provider-test-evidence/." "$out/artifacts/provider-tests/"
    fi
    find "$root/rpmbuild/RPMS" -type f -name '*.rpm' -exec cp -t "$out/artifacts" {} +
    ;;
  deb)
    root="$out/deb"
    # The deb buildroot resolves the published factory index for the same
    # reason the rpm one does: a recipe whose BuildRequires are themselves
    # factory-built (quickshell needs libcpptrace-dev, which Ubuntu does not
    # ship at all -- Debian sid does) can only get them from an earlier
    # wave's published repo. This was missing until #476: PUBLISHED_INDEX was
    # passed to the rpm container only, so every deb cell built with just its
    # distro's archive and a cross-cell BuildRequires was unsatisfiable by
    # construction.
    published_index="$(python3 scripts/published_index.py "$target" "${ARCHITECTURE:-}" --join)"
    # repo.tunaos.org is gone: read it from GHCR through the local shim; the
    # containers that read it run with --network host (docs/R2-GHCR-MIGRATION.md).
    published_index="$(bash "$(dirname "${BASH_SOURCE[0]}")/ghcr-repo-shim.sh" map "$published_index")"
    python3 scripts/tideforge.py render "$recipe" --target "$target" --output "$root/rendered"
    python3 scripts/assemble-deb-source-tree.py "$recipe" "$root" "$target"
    native_deb_source="$(python3 - "$recipe" <<'PY'
import sys
import yaml
recipe = yaml.safe_load(open(sys.argv[1]))
deb = recipe.get("outputs", {}).get("deb", {})
# 1: Ubuntu archive quilt source; upstream: upstream's own 3.0 (native) tree.
print("1" if "native_source" in deb else "upstream" if "upstream_packaging" in deb else "0")
PY
)"
    # A native recipe whose upstream suite cannot run in a root container
    # (gtk4) asks for nocheck; everything else still runs its tests.
    native_deb_nocheck="$(python3 - "$recipe" <<'PY'
import sys
import yaml
recipe = yaml.safe_load(open(sys.argv[1]))
native = recipe.get("outputs", {}).get("deb", {}).get("native_source", {})
print("1" if native.get("nocheck") is True else "0")
PY
)"
    docker run --rm --network host --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
      --env PUBLISHED_INDEX="$published_index" \
      --env NATIVE_DEB_SOURCE="$native_deb_source" \
      --env NATIVE_DEB_NOCHECK="$native_deb_nocheck" \
      ${peer_volume[@]+"${peer_volume[@]}"} \
      --volume "$PWD/public.gpg:/keys/tunaos-public.asc:ro" \
      --volume "$root:/work" --volume "$PWD/scripts:/scripts:ro" "$image" bash -lc '
        set -euo pipefail
        export DEBIAN_FRONTEND=noninteractive
        # Ubuntu keeps a large share of Debian-synced packages in `universe`,
        # and quickshell needs two of them (libcli11-dev, libcpptrace-dev).
        # Debian has no such component and no ubuntu.sources, so this is a
        # no-op there. It is also a no-op when universe is already enabled --
        # the point is that the buildroot must not depend on whichever
        # components the base image happens to ship with.
        if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then
          sed -i -E "s/^Components:.*/Components: main restricted universe multiverse/" \
            /etc/apt/sources.list.d/ubuntu.sources
        fi
        bash /scripts/enable-deb-backports.sh "$(cat /work/source-dir)/debian/control"
        # One flat apt source per declared index, pinned BELOW the distro
        # default of 500 so the published repo can only ever fill a gap. The
        # rpm path learned this the hard way -- priority=999 there exists
        # because a served repo package outranked and replaced a base one
        # (the glib2 Obsoletes incident, publish run 32405815822). A
        # buildroot must take every package it can from its own archive.
        # signed-by names the committed publisher key, mounted from this
        # checkout. It is armored, and apt reads an armored key only from a
        # file named .asc.
        # ca-certificates FIRST, and this ordering is the whole point.
        #
        # The published indexes are served over HTTPS. Adding them before the
        # buildroot has a CA bundle makes apt skip them with a WARNING and
        # exit 0:
        #
        #   W: Failed to fetch https://repo.tunaos.org/tideforge/ubuntu/./InRelease
        #      SSL connection failed: certificate verify failed
        #
        # The cell then failed a hundred lines later at `libcpptrace-dev
        # NOT AVAILABLE`, pointing at the recipe instead of at the buildroot.
        # The Ubuntu archive itself is plain HTTP, which is why everything else
        # resolved and hid this.
        apt-get update -qq
        apt-get install -y --no-install-recommends build-essential ca-certificates
        bash /scripts/add-cell-peer-repo.sh deb
        published_n=0
        for published_url in ${PUBLISHED_INDEX:-}; do
          printf "deb [signed-by=/keys/tunaos-public.asc] %s ./\n" "$published_url" \
            > "/etc/apt/sources.list.d/tunaos-published-${published_n}.list"
          published_host=$(printf "%s" "$published_url" | sed -E "s#^[a-z]+://([^/:]+).*#\\1#")
          printf "Package: *\nPin: origin \"%s\"\nPin-Priority: 100\n" "$published_host" \
            > "/etc/apt/preferences.d/tunaos-published-${published_n}.pref"
          published_n=$((published_n + 1))
        done
        if [ "$published_n" -gt 0 ]; then
          # Not -qq, and the output is inspected: apt treats an unreachable
          # source as a warning and still exits 0, so the only way to notice
          # is to read it. A declared index that cannot be fetched is a
          # buildroot fault and must say so here, not as a missing package.
          # A parallel wave (25 cells) hits repo.tunaos.org at once, so retry
          # transient or rate-limited fetches: 3 attempts, 10s then 30s apart.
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
            # Classify: only a failure on a declared published index is a
            # published-index fault. Failures on the distro archive alone are
            # transient mirror trouble and must not blame the index.
            : > /tmp/apt-published-patterns
            for published_url in ${PUBLISHED_INDEX:-}; do
              printf "%s\n" "${published_url%/}" >> /tmp/apt-published-patterns
            done
            published_failed=0
            grep -E "Failed to fetch|^Err:" /tmp/apt-update.log > /tmp/apt-failed-lines || true
            if [ -s /tmp/apt-published-patterns ] && grep -qF -f /tmp/apt-published-patterns /tmp/apt-failed-lines; then
              published_failed=1
            fi
            if [ "$published_failed" -eq 0 ]; then
              echo "ERROR: the distro archive could not be fetched after 3 attempts (transient mirror fault, not a recipe or published-index problem)" >&2
              echo "--- apt errors (/tmp/apt-update.log) ---" >&2
              grep -E "Failed to fetch|Err:|W:|E:|Warning:|Error:" /tmp/apt-update.log >&2 || true
              exit 1
            fi
            echo "ERROR: a declared published index could not be fetched (see below)." >&2
            echo "       The buildroot cannot see factory-built packages; failing here" >&2
            echo "       rather than later as an unexplained missing dependency." >&2
            # Evidence goes last so it lands in the job log tail. Every
            # diagnostic is `|| true`: it must not change the exit path.
            echo "--- apt errors (/tmp/apt-update.log) ---" >&2
            grep -E "Failed to fetch|Err:|W:|E:|Warning:|Error:" /tmp/apt-update.log >&2 || true
            echo "--- apt version ---" >&2
            apt --version >&2 || true
            apt_helper=/usr/lib/apt/apt-helper
            rm -f /tmp/probe-summary.log
            for published_url in ${PUBLISHED_INDEX:-}; do
              for probe_file in InRelease Release; do
                echo "--- probe: apt-helper download-file ${published_url%/}/${probe_file} ---" >&2
                rm -f "/tmp/probe-${probe_file}"
                probe_rc=0
                "$apt_helper" -o Debug::Acquire::https=true -o Debug::Acquire::http=true download-file "${published_url%/}/${probe_file}" "/tmp/probe-${probe_file}" > "/tmp/probe-${probe_file}.log" 2>&1 || probe_rc=$?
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
        fi
        cd "$(cat /work/source-dir)"
        # apt-get build-dep reports an unsatisfiable dependency as a cascade:
        # the one genuinely missing package is buried under a dozen "but it is
        # not going to be installed" lines for packages that are fine. Printing
        # the policy for each declared build-dep first names the real one, so a
        # failure here does not need a second run to interpret.
        # `|| true` is load-bearing: a recipe whose only Build-Depends is
        # debhelper-compat (every build_system: data package, wayland-protocols
        # included) leaves grep with nothing to print, and grep exits 1 on no
        # match. Under `set -o pipefail` that failed the whole cell right after
        # printing this header. Not hypothetical -- it took out all four
        # wayland-protocols deb cells, and wayland-protocols is a planner
        # canary, so it rides along on every infra change.
        declared_deps=$(
          awk "/^Build-Depends:/{f=1; print; next} f && /^[[:space:]]/{print; next} f{exit}" debian/control \
            | tr "," "\n" | sed -E "s/^Build-Depends: *//; s/\(.*\)//; s/^ +| +$//g" \
            | grep -vE "^$|^debhelper-compat" || true
        )
        if [ -z "$declared_deps" ]; then
          print_build_dependency_availability() {
            echo "==> build-dependency availability"
            echo "(none declared beyond debhelper-compat)"
          }
        else
          print_build_dependency_availability() {
            echo "==> build-dependency availability"
            printf "%s\n" "$declared_deps" | while read -r dep; do
              printf "%-28s %s\n" "$dep" \
                "$(apt-cache policy "$dep" 2>/dev/null | awk "/Candidate:/{print \$2; found=1} END{if(!found) print \"NOT AVAILABLE\"}")"
            done
          }
        fi
        print_build_dependency_availability
        bash /scripts/apt-version-gap-pins.sh "$PWD" \
          | tee /tmp/apt-version-gap-pins.log
        if grep -q "^Wrote version-gap apt pin:" /tmp/apt-version-gap-pins.log; then
          print_build_dependency_availability
        fi
        apt_preferences_dir=${APT_PREFERENCES_DIR:-/etc/apt/preferences.d}
        print_build_dep_failure_diagnostics() {
          echo "==> apt preferences" >&2
          for preference in "$apt_preferences_dir"/*; do
            [ -f "$preference" ] || continue
            cat "$preference" >&2 || true
          done

          echo "==> versioned build-dependency policy" >&2
          mapfile -t versioned_deps < <(
            awk "/^Build-Depends:/ { f=1; sub(/^Build-Depends:[[:space:]]*/, \"\"); printf \"%s\", \$0; next } f && /^[^[:space:]]/ { exit } f { sub(/^[[:space:]]+/, \"\"); printf \" %s\", \$0 } END { print \"\" }" debian/control \
              | tr "," "\n" | tr "|" "\n" \
              | sed -nE "s/^[[:space:]]*([a-z0-9][a-z0-9+.-]*)(:[a-z0-9][a-z0-9-]*)?[[:space:]]*\\([^)]*[<>=][[:space:]]*[^)]*\\).*/\\1/p" \
              | sort -u
          )
          for dep in "${versioned_deps[@]}"; do
            echo "==> apt-cache policy $dep" >&2
            apt-cache policy "$dep" >&2 || true
          done

          mapfile -t pinned_sources < <(
            for preference in "$apt_preferences_dir"/*; do
              [ -f "$preference" ] || continue
              sed -nE "s/^Package: src:([a-z0-9][a-z0-9+.-]*)$/\\1/p" "$preference"
            done | sort -u
          )
          for source in "${pinned_sources[@]}"; do
            source_binaries=$(
              apt-cache dumpavail 2>/dev/null \
                | awk -v source="$source" "BEGIN { RS=\"\"; FS=\"\\n\" } { package=\"\"; source_name=\"\"; for (i=1; i<=NF; i++) { if (\$i ~ /^Package: /) { package=\$i; sub(/^Package: /, \"\", package) } else if (\$i ~ /^Source: /) { source_name=\$i; sub(/^Source: /, \"\", source_name); split(source_name, source_parts, \" \"); source_name=source_parts[1] } } if (package != \"\" && (source_name == source || (source_name == \"\" && package == source))) print package }" \
                | sort -u || true
            )
            while IFS= read -r binary; do
              [ -n "$binary" ] || continue
              echo "==> apt-cache policy $binary (source $source)" >&2
              apt-cache policy "$binary" >&2 || true
            done <<< "$source_binaries"
          done
        }
        apt-get build-dep -y --no-install-recommends "$PWD" || {
          rc=$?
          print_build_dep_failure_diagnostics
          exit "$rc"
        }
        if [ "$NATIVE_DEB_SOURCE" = 1 ]; then
          # Build the changed quilt source, including the exact original
          # tarball, before compiling the native binary package.
          dpkg-buildpackage -us -uc -S -sa
          mkdir -p /work/artifacts/source
          cp ../*.dsc ../*.orig.tar.xz ../*.debian.tar.xz \
            ../*.changes ../*.buildinfo /work/artifacts/source/
          cp -a ../original-source/. /work/artifacts/source/
        elif [ "$NATIVE_DEB_SOURCE" = upstream ]; then
          # A 3.0 (native) source is one tarball; a 3.0 (quilt) one adds the
          # orig (the release-tag archive) and a debian tarball.
          dpkg-buildpackage -us -uc -S -sa
          mkdir -p /work/artifacts/source
          cp ../*.dsc ../*.tar.* ../*.changes ../*.buildinfo /work/artifacts/source/
          cp -a ../original-source/. /work/artifacts/source/
        fi
        if [ "$NATIVE_DEB_NOCHECK" = 1 ]; then
          DEB_BUILD_OPTIONS=nocheck dpkg-buildpackage -us -uc -b
        else
          dpkg-buildpackage -us -uc -b
        fi
        mkdir -p /work/artifacts
        cp ../*.deb /work/artifacts/
        if [ "$NATIVE_DEB_SOURCE" = 1 ] || [ "$NATIVE_DEB_SOURCE" = upstream ]; then
          cp ../*.changes ../*.buildinfo /work/artifacts/source/
        fi
      '
    cp "$root"/artifacts/*.deb "$out/artifacts/"
    if [[ $native_deb_source == 1 || $native_deb_source == upstream ]]; then
      cp -a "$root/artifacts/source" "$out/artifacts/"
    fi
    ;;
  pkg.tar.zst)
    root="$out/arch"
    python3 scripts/tideforge.py render "$recipe" --target "$target" --output "$root"
    docker run --rm --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
      --env TUNAOS_ARCHITECTURE="$ARCHITECTURE" \
      --volume "$PWD/scripts:/scripts:ro" \
      --volume "$root:/work" --workdir /work "$image" bash -lc '
        set -euo pipefail
        bash /scripts/arch-native-policy.sh configure "$TUNAOS_ARCHITECTURE"
        pacman -Syu --noconfirm
        pacman -S --needed --noconfirm base-devel sudo
        useradd --create-home builder
        echo "builder ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/builder
        chmod 0440 /etc/sudoers.d/builder
        chown -R builder:builder /work
        su builder -s /bin/bash -c "cd /work && PKGDEST=/work/artifacts makepkg --syncdeps --noconfirm"
        pacman -Qip /work/artifacts/*.pkg.tar.* > /work/package-info.txt
      '
    cp "$root"/artifacts/*.pkg.tar.* "$out/artifacts/"
    cp "$root/package-info.txt" "$out/package-info.txt"
    ;;
  gpkg)
    # Gentoo (ADR 0002): the recipe renders to an ebuild in a one-package
    # overlay, which emerge builds into a gpkg inside the stage3. Portage
    # fetches nothing: the sources the fetch above verified against the
    # recipe's sha256 are staged under the names the ebuild's SRC_URI gives
    # them, and the Manifest is written from those bytes.
    root="$out/gentoo"
    # A recipe that declares outputs.gpkg.wave is the head of a wave (#1253):
    # its members render into the same overlay, and every member's sources are
    # staged, so Portage builds the set in dependency order.
    mapfile -t wave_recipes < <(python3 - "$recipe" <<'PY'
import pathlib, sys
sys.path.insert(0, "scripts")
import tideforge
for path in tideforge.gentoo_wave_recipes(pathlib.Path(sys.argv[1])):
    print(path)
PY
)
    mkdir -p "$root/distfiles" "$root/artifacts"
    atoms=()
    for member in "${wave_recipes[@]}"; do
      if [[ $member != "$recipe" ]]; then
        python3 scripts/tideforge.py validate "$member"
        python3 scripts/verify-tideforge-source.py "$member" --cache-dir "$HOME/.cache/tideforge/sources"
      fi
      python3 scripts/tideforge.py render "$member" --target "$target" --output "$root/overlay"
      member_sources="$root/sources/$(basename "$(dirname "$member")")"
      python3 scripts/fetch-tideforge-sources.py "$member" "$member_sources" \
        --cache-dir "$HOME/.cache/tideforge/sources"
      atom=$(python3 - "$member" "$target" "$member_sources" "$root/distfiles" <<'PY'
import pathlib, shutil, sys
sys.path.insert(0, "scripts")
import tideforge
recipe = tideforge.load_yaml(pathlib.Path(sys.argv[1]))
sources, distfiles = pathlib.Path(sys.argv[3]), pathlib.Path(sys.argv[4])
for index, source in enumerate(tideforge.source_entries(recipe, sys.argv[2])):
    shutil.copyfile(sources / tideforge.source_filename(source, index),
                    distfiles / tideforge.gentoo_distfile(recipe, source, index))
print(tideforge.gentoo_atom(recipe))
PY
)
      atoms+=("$atom")
    done
    rm -f "$root/failure.log"
    status=0
    docker run --rm --env SOURCE_DATE_EPOCH --env TZ --env LANG --env LC_ALL \
      --env ATOMS="${atoms[*]}" \
      --volume "$root:/work" --volume "$PWD/scripts:/scripts:ro" "$image" \
      bash /scripts/gentoo-build-cell.sh || status=$?
    if ((status != 0)); then
      # shellcheck source=scripts/gh-annotate.sh
      source "$PWD/scripts/gh-annotate.sh"
      gh_report_failure "gentoo build failed (${atoms[*]})" "$root/failure.log"
      exit "$status"
    fi
    cp "$root"/artifacts/*.gpkg.tar "$out/artifacts/"
    ;;
  *) echo "unsupported package format: $FORMAT" >&2; exit 2 ;;
esac

find "$out/artifacts" -type f -print
