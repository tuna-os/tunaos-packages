#!/usr/bin/env bash

# Host-mock backend for build-chain.sh.
#
# Contract supplied by the orchestrator:
#   globals: BUILD_IMAGE, DIST, FORCE, LOCAL_REPO, MOCK_CONFIG, REPO_ROOT,
#            SCRIPT_DIR, SRPM_BCOND_ARGS, MOCK_BCOND_ARGS
#   functions: _keep_failure_logs, check_package_exists, checks_run_for, find_spec, package_bcond_args,
#              prepare_sources, record_buildroot_manifest

# Install the key the [tunaos-*] repos name where host mock looks for it.
# Mock copies /etc/pki/mock/RPM-GPG-KEY-* into the bootstrap chroot, where dnf
# runs. The podman backend mounts the same file. Also used by `just build`.
ensure_mock_key() {
    local key="${1:-/etc/pki/mock/RPM-GPG-KEY-tunaos}"

    cmp -s "${REPO_ROOT}/public.gpg" "$key" && return 0
    if install -D -m 0644 "${REPO_ROOT}/public.gpg" "$key" 2>/dev/null; then
        echo "==> Installed public.gpg as ${key}"
        return 0
    fi
    echo "ERROR: mock needs the tunaOS signing key at ${key}, and this user cannot write it. Run:" >&2
    echo "  sudo install -D -m 0644 ${REPO_ROOT}/public.gpg ${key}" >&2
    return 1
}

# --- Mock backend ---
build_package_mock() {
    local pkg_dir="$1"
    local spec_override="$2"

    local spec pkg_name abs_pkg_dir builddir
    spec="$(find_spec "$pkg_dir" "$spec_override")"
    pkg_name="$(basename "$spec" .spec)"
    abs_pkg_dir="${REPO_ROOT}/${pkg_dir}"

    if ! $FORCE && check_package_exists "$pkg_name" "$spec"; then
        return 0
    fi

    echo "==> [${pkg_name}] Building (mock) from ${pkg_dir}"

    builddir="$(mktemp -d)"
    # shellcheck disable=SC2064
    trap "rm -rf '${builddir}'" RETURN

    prepare_sources "$builddir" "$spec" "$abs_pkg_dir"
    # Reached after a failure only in the retry pass, where build_package runs
    # as an if-condition and set -e is off.
    local prepared=$?
    if [[ $prepared -ne 0 ]]; then
        _keep_failure_logs
        return 1
    fi

    # Build SRPM inside the container (to ensure macros like %autorelease are available)
    local spec_basename
    spec_basename="$(basename "$spec")"
    # Both the SRPM build and mock take these: builddep reads the SRPM's header.
    local pkg_bcond_args=()
    read -ra pkg_bcond_args <<< "$(package_bcond_args "$pkg_name")"
    echo "==> [${pkg_name}] Building SRPM..."
    podman run --rm \
        --pull=always \
        -v "${builddir}:/builddir:Z" \
        "${BUILD_IMAGE}" \
        rpmbuild -bs "/builddir/SPECS/${spec_basename}" \
            --define "_topdir /builddir" \
            --define "dist ${DIST}" \
            "${SRPM_BCOND_ARGS[@]}" "${pkg_bcond_args[@]}" 2>&1 | tee "${builddir}/srpm.log"

    local srpm
    srpm="$(find "${builddir}/SRPMS" -name "*.src.rpm" | head -1)"
    if [[ -z "$srpm" ]]; then
        echo "ERROR: No SRPM produced for ${pkg_name}" >&2
        _keep_failure_logs "No SRPM produced for ${pkg_name}"
        return 1
    fi

    echo "==> [${pkg_name}] Rebuilding with mock (uniqueext=${pkg_name})..."
    local resultdir="${builddir}/results"
    mkdir -p "$resultdir"

    # Ensure the local repo metadata is up-to-date before mock starts,
    # locked to prevent parallel jobs from corrupting it.
    flock "${LOCAL_REPO}/repo.lock" -c "createrepo_c --update \"${LOCAL_REPO}\""

    local mock_check_flag="--nocheck"
    checks_run_for "$pkg_name" && mock_check_flag=""

    flock "${LOCAL_REPO}/repo.lock" -c "
        mock -r \"${MOCK_CONFIG}\" \\
            --uniqueext=\"${pkg_name}\" \\
            --rebuild \"$srpm\" \\
            --resultdir=\"$resultdir\" \\
            --define \"dist ${DIST}\" \\
            ${mock_check_flag} ${MOCK_BCOND_ARGS} ${pkg_bcond_args[*]} \\
            --no-clean \\
            --no-cleanup-after || {
                echo 'ERROR: mock failed. Printing build.log:';
                cat \"$resultdir/build.log\" || true;
                echo 'ERROR: Printing root.log:';
                cat \"$resultdir/root.log\" || true;
                exit 1;
            }
        "

    local rpm_count=0
    while IFS= read -r -d '' rpm; do
        cp "$rpm" "${LOCAL_REPO}/"
        echo "==> [${pkg_name}] -> $(basename "$rpm")"
        rpm_count=$(( rpm_count + 1 ))
    done < <(find "$resultdir" -name "*.rpm" ! -name "*.src.rpm" -print0)

    record_buildroot_manifest "$resultdir" "$pkg_name"

    if [[ $rpm_count -eq 0 ]]; then
        echo "ERROR: No RPMs produced for ${pkg_name}" >&2
        _keep_failure_logs "No RPMs produced for ${pkg_name}"
        return 1
    fi

    echo "==> [${pkg_name}] Built ${rpm_count} RPM(s)"
}
