"""fwupd and libsoup3 skip %check on Hummingbird, python3.15 only on its aarch64 config, and nothing else does (#1308, #1252, #1688).

Factory cells pass --with-checks. fwupd's fu-engine-gtypes-test aborts there on
"g_hmac_new: GLib HMAC is disabled for FIPS compliance", which is the target's
GLib and not fwupd, and its spec hardcodes enable_tests so no bcond reaches it.
libsoup3's ntlm-test aborts for the same reason: its probe calls g_hmac_new(),
which logs a warning there, and warnings are fatal under g_test.
python3.15's test_c_stack_unwind fails in the aarch64 `shared` job (#1688). No
x86_64 failure is reported, so that config keeps %check.
cockpit hits the same disabled HMAC and must NOT be exempted (#1668):
cockpit_auth_nonce() in src/ws/cockpitauth.c builds the session cookie and CSRF
token with g_compute_hmac_for_data(), which returns NULL there. Every login
would get the same cookie, so its failing %check has to keep failing the build.

These tests run both real backends against stub podman, mock and createrepo_c
commands and read the arguments mock was given.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-chain.sh"

# rpmbuild -bs leaves an SRPM; anything else is the mock run, which leaves an RPM.
PODMAN = """#!/usr/bin/env bash
for a in "$@"; do [[ "$a" == *:/builddir:Z ]] && dir="${a%%:*}"; done
if [[ " $* " == *" rpmbuild -bs "* ]]; then touch "$dir/SRPMS/x.src.rpm"; exit 0; fi
printf '%s\\n' "$*" > "$MOCK_ARGS"; touch "$dir/results/x.rpm"
"""
MOCK = """#!/usr/bin/env bash
printf '%s\\n' "$*" > "$MOCK_ARGS"
for a in "$@"; do [[ "$a" == --resultdir=* ]] && touch "${a#*=}/x.rpm"; done
exit 0
"""


def exemption_block() -> str:
    """The per-package tables and helpers, which the backends call."""
    match = re.search(r"^NOCHECK_PACKAGES=\(.*?^# --- Helpers ---$", SCRIPT.read_text(), re.S | re.M)
    assert match, "build-chain.sh defines no per-package %check exemption"
    return match.group(0)


def skips_check(tmp_path: Path, backend: str, package: str, config: str,
                with_checks: bool = True) -> bool:
    """Whether the backend's mock invocation for `package` carries --nocheck."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {"podman": PODMAN, "mock": MOCK,
                       "createrepo_c": "#!/usr/bin/env bash\n"}.items():
        (stubs / name).write_text(body)
        (stubs / name).chmod(0o755)
    (tmp_path / "repo").mkdir()
    args = tmp_path / "mock-args"
    harness = f"""
set -euo pipefail
WITH_CHECKS={str(with_checks).lower()} MOCK_CONFIG={config}
REPO_ROOT={ROOT} SCRIPT_DIR={ROOT}/scripts LOCAL_REPO={tmp_path}/repo
FORCE=true ALMA_CANDIDATE=false BUILD_IMAGE=image DIST=.bfin1 MOCK_BCOND_ARGS=
SRPM_BCOND_ARGS=() UTAH_MOUNT_ARGS=() ALMA_KEY_MOUNT_ARGS=()
log() {{ :; }}; err() {{ echo "$*" >&2; }}
find_spec() {{ echo "$1/$(basename "$1").spec"; }}
prepare_sources() {{ mkdir -p "$1/SRPMS"; }}
record_buildroot_manifest() {{ :; }}
{exemption_block()}
source {ROOT}/scripts/lib/build-chain/{backend}.sh
build_package_{backend} src/hummingbird/{package} ""
"""
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "MOCK_ARGS": str(args)}
    env.pop("MOCK_CACHE_DIR", None)
    proc = subprocess.run(["bash", "-c", harness], capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert "--rebuild" in args.read_text(), "the stub never saw the mock invocation"
    return "--nocheck" in args.read_text()


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize(("package", "config", "skipped"), [
    ("fwupd", "hummingbird-ci", True),
    ("fwupd", "hummingbird-ci-aarch64", True),
    ("libsoup3", "hummingbird-ci", True),
    ("libsoup3", "hummingbird-ci-aarch64", True),
    ("python3.15", "hummingbird-ci", False),
    ("python3.15", "hummingbird-ci-aarch64", True),
    ("python3.15", "fedora-44-ci", False),
    ("python3.150", "hummingbird-ci-aarch64", False),
    ("cockpit", "hummingbird-ci", False),
    ("cockpit", "hummingbird-ci-aarch64", False),
    ("samba", "hummingbird-ci-aarch64", False),
    ("fwupd-efi", "hummingbird-ci", False),
    ("fwupd", "fedora-44-ci", False),
    ("libsoup3", "fedora-44-ci", False),
])
def test_only_exempt_packages_on_hummingbird_skip_check(tmp_path, backend, package, config, skipped):
    assert skips_check(tmp_path, backend, package, config) is skipped


@pytest.mark.parametrize("backend", ["podman", "mock"])
def test_without_with_checks_every_package_still_skips_check(tmp_path, backend):
    assert skips_check(tmp_path, backend, "samba", "fedora-44-ci", with_checks=False)


@pytest.mark.parametrize(("array", "expected"), [
    ("NOCHECK_PACKAGES", ["fwupd", "libsoup3"]),
    ("NOCHECK_AARCH64_PACKAGES", ["python3.15"]),
])
def test_the_lists_hold_only_the_known_exemptions(array, expected):
    """Each entry hides a test suite, so adding one has to be deliberate."""
    listed = re.search(rf"^{array}=\((.*?)\)", exemption_block(), re.S | re.M)[1].split()
    assert listed == expected


SPEC = """%install
make install
%check
make check
%find_lang %{name}
%files
"""


@pytest.mark.parametrize(("package", "hoisted"), [("fwupd", True), ("samba", False)])
def test_the_find_lang_hoist_follows_the_exemption(tmp_path, package, hoisted):
    """--nocheck drops the whole %check section, so a %find_lang in it must move
    for an exempt package exactly as it does when checks are off everywhere."""
    spec = tmp_path / f"{package}.spec"
    spec.write_text(SPEC)
    proc = subprocess.run(["bash", "-c", f"""
set -euo pipefail
WITH_CHECKS=true MOCK_CONFIG=hummingbird-ci
{exemption_block()}
source {ROOT}/scripts/lib/build-chain/sources.sh
hoist_find_lang_out_of_check {spec} {package}
"""], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    text = spec.read_text()
    assert (text.index("%find_lang") < text.index("%check")) is hoisted
