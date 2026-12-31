"""A Hummingbird aarch64 chain does not attempt intel-media-driver-free (#1668).

Its dist-git spec says `ExclusiveArch: i686 x86_64`, so the aarch64 build could
only fail. These tests run the real scheduler under --dry-run, in both tier and
stream mode, and read what it says it would build.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHAIN = ROOT / "scripts" / "build-chain.sh"
SKIPPED = "intel-media-driver-free"
OTHER = "intel-gmmlib"


def run_chain(tmp_path: Path, config: str, *extra: str, budget: str | None = None) -> str:
    lines = ["tiers:", "  - name: layer-00", "    packages:"]
    for name in (SKIPPED, OTHER):
        package = tmp_path / "src" / name
        package.mkdir(parents=True)
        (package / f"{name}.spec").write_text(f"Name: {name}\nVersion: 1\nRelease: 1\n")
        lines.append(f"      - path: {os.path.relpath(package, ROOT)}")
    manifest = tmp_path / "order.yml"
    manifest.write_text("\n".join(lines) + "\n")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "createrepo_c").write_text("#!/bin/sh\nexit 0\n")
    (stubs / "createrepo_c").chmod(0o755)
    repodata = tmp_path / "utah" / "repository" / "repodata"
    repodata.mkdir(parents=True)
    (repodata / "repomd.xml").write_text("")
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}",
           "UTAH_REPO_DIR": str(tmp_path / "utah")}
    for name in ("CHAIN_BUDGET_SECONDS", "CHAIN_DEFERRED_MARKER", "CHAIN_PACKAGES_FILE",
                 "TUNAOS_REPO_DIR"):
        env.pop(name, None)
    if budget is not None:
        env["CHAIN_BUDGET_SECONDS"] = budget
    proc = subprocess.run(
        ["bash", str(CHAIN), "--manifest", str(manifest), "--mock-config", config,
         "--dist", ".bfin1", "--local-repo", str(tmp_path / "repo"), "--dry-run", *extra],
        env=env, capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout


def would_build(output: str, name: str) -> bool:
    return f"[{name}] [dry-run] Would build" in output


MODES = pytest.mark.parametrize("mode", [(), ("--stream",)], ids=["tier", "stream"])


@MODES
def test_hummingbird_aarch64_skips_it_and_does_not_count_it(tmp_path, mode):
    output = run_chain(tmp_path, "hummingbird-ci-aarch64", *mode)
    assert not would_build(output, SKIPPED)
    assert would_build(output, OTHER)
    assert "not built on aarch64" in output
    assert "Packages built:  1\n" in output


@MODES
@pytest.mark.parametrize("config", ["hummingbird-ci", "fedora-44-ci-aarch64", "fedora-44-ci"])
def test_every_other_chain_still_builds_it(tmp_path, mode, config):
    output = run_chain(tmp_path, config, *mode)
    assert would_build(output, SKIPPED)
    assert would_build(output, OTHER)
    assert "Packages built:  2\n" in output


@MODES
def test_the_skipped_package_is_not_deferred_either(tmp_path, mode):
    output = run_chain(tmp_path, "hummingbird-ci-aarch64", *mode, budget="0")
    assert "Deferred (deadline): 1\n" in output
