"""spectool must parse a spec that %include's one of its own source files (#1668).

grub2.spec does `%include %{SOURCE1}` (grub.macros).  Unless spectool is told
that %{_sourcedir} is the staged SOURCES directory, it looks in
/root/rpmbuild/SOURCES and cannot parse the spec at all.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "scripts/lib/build-chain"

# Like rpmdev-spectool on grub2: parsing needs grub.macros in %{_sourcedir}.
SPECTOOL = """#!/usr/bin/env bash
sourcedir=/nonexistent args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
    [[ "${args[i]}" != --define ]] || sourcedir="${args[i+1]#_sourcedir }"
done
if [[ ! -f "$sourcedir/grub.macros" ]]; then
    echo "error: Unable to open $sourcedir/grub.macros" >&2
    echo "RPM Failed to parse spec file." >&2
    exit 1
fi
"""

# Stands in for a container: runs nothing, records the command line.
PODMAN = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$CALLS"
"""


def run(tmp_path: Path, tools: dict[str, str], body: str, cache: bool):
    package = tmp_path / "repo/src/grub2"
    package.mkdir(parents=True)
    (package / "grub2.spec").write_text("Source1: grub.macros\n%include %{SOURCE1}\n")
    (package / "grub.macros").write_text("# macros\n")
    (tmp_path / "local").mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, text in tools.items():
        (bindir / name).write_text(text)
        (bindir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}",
           "CALLS": str(tmp_path / "calls")}
    env.pop("RPM_SOURCES_CACHE", None)
    if cache:
        env["RPM_SOURCES_CACHE"] = str(tmp_path / "cache")
    script = f"""
        set -euo pipefail
        log() {{ echo "$*"; }}
        err() {{ echo "ERROR: $*" >&2; }}
        checks_run_for() {{ return 0; }}
        FORCE=true DIST=.el10 BUILD_IMAGE=image SPECTOOL_ATTEMPTS=1
        REPO_ROOT="{tmp_path}/repo" LOCAL_REPO="{tmp_path}/local"
        for module in "{MODULES}"/*.sh; do source "$module"; done
        {body}
    """
    return subprocess.run(["bash", "-c", script], env=env, cwd=tmp_path,
                          capture_output=True, text=True, check=False)


def prepare(tmp_path: Path) -> str:
    package = tmp_path / "repo/src/grub2"
    return f'prepare_sources "{tmp_path}/build" "{package}/grub2.spec" "{package}"'


@pytest.mark.parametrize("cache", [False, True])
def test_the_staged_sources_are_the_sourcedir_on_the_host(tmp_path, cache):
    result = run(tmp_path, {"spectool": SPECTOOL}, prepare(tmp_path), cache)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("cache", [False, True])
def test_the_staged_sources_are_the_sourcedir_in_the_container(tmp_path, cache):
    if shutil.which("spectool"):
        pytest.skip("a host spectool is used instead of podman")
    result = run(tmp_path, {"podman": PODMAN}, prepare(tmp_path), cache)
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "calls").read_text().splitlines()
    assert [" spectool -g " in calls[0], " spectool -l " in calls[1]] == [True, True]
    for call in calls:
        assert "--define _sourcedir /builddir/SOURCES " in call


@pytest.mark.parametrize("cache", [False, True])
def test_the_native_backend_passes_the_sourcedir(tmp_path, cache):
    # verify_staged_sources is stubbed so only the download call is under test;
    # the failing dnf stops the build right after it.
    tools = {"spectool": SPECTOOL, "dnf": "#!/bin/sh\nexit 1\n"}
    result = run(tmp_path, tools,
                 "verify_staged_sources() { echo staged; }\n"
                 "build_package_native src/grub2 ''", cache)
    assert "staged" in result.stdout, result.stderr
