"""ffmpeg is built without chromaprint on Hummingbird (#1541).

ffmpeg BuildRequires chromaprint, and libchromaprint requires ffmpeg's own
libavutil-free. Our prefix outranks Fedora, so the buildroot takes the served
libavutil-free, which needs GLIBC_2.44, while glibc is excluded from that
prefix. ffmpeg could then never be rebuilt to fix it.

Both real backends run against stub podman, mock and createrepo_c commands,
and the tests read the arguments rpmbuild and mock were given. The bconds must
reach both: mock's builddep reads the SRPM header.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-chain.sh"

PODMAN = """#!/usr/bin/env bash
for a in "$@"; do [[ "$a" == *:/builddir:Z ]] && dir="${a%%:*}"; done
if [[ " $* " == *" rpmbuild -bs "* ]]; then
    printf '%s\\n' "$*" > "$SRPM_ARGS"; touch "$dir/SRPMS/x.src.rpm"; exit 0
fi
printf '%s\\n' "$*" > "$MOCK_ARGS"; touch "$dir/results/x.rpm"
"""
MOCK = """#!/usr/bin/env bash
printf '%s\\n' "$*" > "$MOCK_ARGS"
for a in "$@"; do [[ "$a" == --resultdir=* ]] && touch "${a#*=}/x.rpm"; done
exit 0
"""


def function(name: str) -> str:
    match = re.search(rf"^{name}\(\) \{{.*?^}}$", SCRIPT.read_text(), re.S | re.M)
    return match.group(0) if match else ""


def build(tmp_path: Path, backend: str, packages: list[str], config: str) -> list[tuple[str, str]]:
    """(rpmbuild -bs args, mock args) for each package, built in one shell."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {"podman": PODMAN, "mock": MOCK,
                       "createrepo_c": "#!/usr/bin/env bash\n"}.items():
        (stubs / name).write_text(body)
        (stubs / name).chmod(0o755)
    (tmp_path / "repo").mkdir()
    builds = "\n".join(
        f'SRPM_ARGS={tmp_path}/srpm-{i} MOCK_ARGS={tmp_path}/mock-{i}\n'
        f'export SRPM_ARGS MOCK_ARGS\n'
        f'build_package_{backend} src/hummingbird/{package} ""'
        for i, package in enumerate(packages))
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
checks_run_for() {{ true; }}
{function("add_package_bconds")}
source {ROOT}/scripts/lib/build-chain/{backend}.sh
{builds}
"""
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}"}
    env.pop("MOCK_CACHE_DIR", None)
    proc = subprocess.run(["bash", "-c", harness], capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    return [((tmp_path / f"srpm-{i}").read_text(), (tmp_path / f"mock-{i}").read_text())
            for i in range(len(packages))]


@pytest.mark.parametrize("backend", ["podman", "mock"])
@pytest.mark.parametrize("config", ["hummingbird-ci", "hummingbird-ci-aarch64"])
def test_ffmpeg_drops_chromaprint_and_the_next_package_does_not(tmp_path, backend, config):
    (ffmpeg_srpm, ffmpeg_mock), (srpm, mock) = build(
        tmp_path, backend, ["ffmpeg", "samba"], config)
    assert "--without chromaprint" in ffmpeg_srpm
    assert "--without=chromaprint" in ffmpeg_mock
    assert "--without chromaprint" not in srpm
    assert "--without=chromaprint" not in mock


@pytest.mark.parametrize("backend", ["podman", "mock"])
def test_other_targets_keep_chromaprint(tmp_path, backend):
    [(srpm, mock)] = build(tmp_path, backend, ["ffmpeg"], "fedora-44-ci")
    assert "--without chromaprint" not in srpm
    assert "--without=chromaprint" not in mock
