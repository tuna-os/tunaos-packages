"""Per-package bconds are off on Hummingbird, and only there (#1308).

Publish run 51335185694 was refused because samba did not build. Its spec turns
the Ceph bconds on for Fedora, and Fedora 44's Ceph libraries need ICU 77 while
the target ships ICU 78, so builddep cannot resolve.

giflib, opus, wavpack and openjph likewise drop their MinGW subpackages.

The flags must reach the SRPM build, whose header builddep reads, and mock. As
in test_hummingbird_check_exemption.py, both real backends run against stubs.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-chain.sh"
NO_CEPH = ["vfs_cephfs", "vfs_ceph_rgw", "ceph_mutex"]

PODMAN = """#!/usr/bin/env bash
for a in "$@"; do [[ "$a" == *:/builddir:Z ]] && dir="${a%%:*}"; done
if [[ " $* " == *" rpmbuild -bs "* ]]; then
    printf '%s\\n' "$*" > "$ARGS_DIR/srpm"; touch "$dir/SRPMS/x.src.rpm"; exit 0
fi
printf '%s\\n' "$*" > "$ARGS_DIR/mock"; touch "$dir/results/x.rpm"
"""
MOCK = """#!/usr/bin/env bash
printf '%s\\n' "$*" > "$ARGS_DIR/mock"
for a in "$@"; do [[ "$a" == --resultdir=* ]] && touch "${a#*=}/x.rpm"; done
exit 0
"""


def policy_block() -> str:
    """The per-package tables and helpers, lifted verbatim."""
    match = re.search(r"^NOCHECK_PACKAGES=\(.*?^# --- Helpers ---$", SCRIPT.read_text(), re.S | re.M)
    assert match, "build-chain.sh has no per-package build policy"
    return match.group(0)


def without_flags(tmp_path: Path, backend: str, package: str, config: str) -> dict[str, list[str]]:
    """The bconds that the SRPM build and the mock run each turn off."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {"podman": PODMAN, "mock": MOCK,
                       "createrepo_c": "#!/usr/bin/env bash\n"}.items():
        (stubs / name).write_text(body)
        (stubs / name).chmod(0o755)
    (tmp_path / "repo").mkdir()
    harness = f"""
set -euo pipefail
WITH_CHECKS=true MOCK_CONFIG={config}
REPO_ROOT={ROOT} SCRIPT_DIR={ROOT}/scripts LOCAL_REPO={tmp_path}/repo
FORCE=true ALMA_CANDIDATE=false BUILD_IMAGE=image DIST=.bfin1 MOCK_BCOND_ARGS=
SRPM_BCOND_ARGS=() UTAH_MOUNT_ARGS=() ALMA_KEY_MOUNT_ARGS=()
log() {{ :; }}; err() {{ echo "$*" >&2; }}
find_spec() {{ echo "$1/$(basename "$1").spec"; }}
prepare_sources() {{ mkdir -p "$1/SRPMS"; }}
record_buildroot_manifest() {{ :; }}
{policy_block()}
source {ROOT}/scripts/lib/build-chain/{backend}.sh
build_package_{backend} src/hummingbird/{package} ""
[[ -z "${{SRPM_BCOND_ARGS[*]}}${{MOCK_BCOND_ARGS}}" ]] || {{ echo "shared globals changed" >&2; exit 1; }}
"""
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "ARGS_DIR": str(tmp_path)}
    env.pop("MOCK_CACHE_DIR", None)
    proc = subprocess.run(["bash", "-c", harness], capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    return {step: re.findall(r"--without[ =](\S+)", (tmp_path / step).read_text())
            for step in ("srpm", "mock")}


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize(("package", "config", "expected"), [
    ("samba", "hummingbird-ci", NO_CEPH),
    ("samba", "hummingbird-ci-aarch64", NO_CEPH),
    ("samba", "fedora-44-ci", []),
    ("samba", "centos-stream-10-ci", []),
    ("fwupd", "hummingbird-ci-aarch64", []),
    ("samba-extras", "hummingbird-ci", []),
])
def test_only_samba_on_hummingbird_drops_ceph(tmp_path, backend, package, config, expected):
    assert without_flags(tmp_path, backend, package, config) == {"srpm": expected, "mock": expected}


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize(("config", "expected"), [
    ("hummingbird-ci", ["opencv", "onnx"]),
    ("hummingbird-ci-aarch64", ["opencv", "onnx"]),
    ("fedora-44-ci", []),
    ("centos-stream-10-ci", []),
])
def test_gstreamer_bad_drops_opencv_and_onnx_on_hummingbird(tmp_path, backend, config, expected):
    """Fedora 44's opencv and onnxruntime cannot install beside what we serve (#1252).

    opencv needs OpenEXR 3.2 and we serve 3.4. onnxruntime needs an older
    abseil-cpp than our webrtc-audio-processing.
    """
    flags = without_flags(tmp_path, backend, "gstreamer1-plugins-bad-free", config)
    assert flags == {"srpm": expected, "mock": expected}


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize("package", ["giflib", "opus", "wavpack", "openjph", "libdeflate"])
@pytest.mark.parametrize(("config", "expected"), [
    ("hummingbird-ci", ["mingw"]),
    ("hummingbird-ci-aarch64", ["mingw"]),
    ("fedora-44-ci", []),
])
def test_these_packages_drop_mingw_on_hummingbird(tmp_path, backend, package, config, expected):
    """Fedora 44 cannot build their Rawhide MinGW subpackages (#1308)."""
    assert without_flags(tmp_path, backend, package, config) == {"srpm": expected, "mock": expected}


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize(("config", "expected"), [
    ("hummingbird-ci", ["glade"]),
    ("hummingbird-ci-aarch64", ["glade"]),
    ("fedora-44-ci", []),
])
def test_anaconda_drops_glade_on_hummingbird(tmp_path, backend, config, expected):
    """Fedora 44's glade-libs needs libxml2.so.2, which Hummingbird's libxml2 hides (#1668)."""
    assert without_flags(tmp_path, backend, "anaconda", config) == {"srpm": expected, "mock": expected}
