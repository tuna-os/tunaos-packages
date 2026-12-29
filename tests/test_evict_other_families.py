"""A mixed family prefix loses the other family's RPMs, and nothing else (#1498).

gnome50/10-stream-aarch64 and xfce/10-stream-aarch64 were published with each
other's RPMs. All of them carry the publisher's signature, so --evict-foreign
keeps them. manifests/evicted-sources.yaml names, per prefix, the source
packages to drop.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "publish-rpm-wave.sh"
MANIFEST = ROOT / "manifests" / "evicted-sources.yaml"
GNOME = ("gnome50/10-stream-aarch64", "build-order.yml")
XFCE = ("xfce/10-stream-aarch64", "build-order-xfce.yml")

# RPM file name -> its %{SOURCERPM}. Subpackage names differ from the source's
# on purpose: the source package decides, not the file name.
SOURCES = {
    "mutter-50.0-4.el10.aarch64.rpm": "mutter-50.0-4.el10.src.rpm",
    "mozjs140-devel-140.1-1.el10.aarch64.rpm": "mozjs140-140.1-1.el10.src.rpm",
    "python3-dbusmock-0.3-1.el10.noarch.rpm": "python-dbusmock-0.3-1.el10.src.rpm",
    "gdm-50.0-3.el10.aarch64.rpm": "gdm-50.0-3.el10.src.rpm",
    "xfce4-panel-4.21.3-1.el10.aarch64.rpm": "xfce4-panel-4.21.3-1.el10.src.rpm",
    "xfwl4-4.21.0-1.el10.aarch64.rpm": "xfwl4-4.21.0-1.el10.src.rpm",
    "Thunar-devel-4.21.7-1.el10.aarch64.rpm": "thunar-4.21.7-1.el10.src.rpm",
    "mystery-1-1.el10.aarch64.rpm": "mystery-1-1.el10.src.rpm",
    "gnome-shell-50.0-5.el10.aarch64.rpm": "gnome-shell-50.0-5.el10.src.rpm",
    "xfdesktop-4.21.1-2.el10.aarch64.rpm": "xfdesktop-4.21.1-2.el10.src.rpm",
}
GNOME_RPMS = {n for n in SOURCES if n.startswith(("mutter", "mozjs", "python3", "gdm"))}
XFCE_RPMS = {n for n in SOURCES if n.startswith(("xfce4", "xfwl4", "Thunar"))}


@pytest.fixture
def publish(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stubs = {
        "rpmsign": "exit 0",
        "gpg": 'while [ $# -gt 0 ]; do [ "$1" = --output ] && echo sig > "$2"; shift; done',
        "createrepo_c": 'for last; do :; done; mkdir -p "$last/repodata"; '
                        'echo "<repomd/>" > "$last/repodata/repomd.xml"',
        # Only the SOURCERPM query is answered; an unknown file is unreadable.
        "rpm": 'case "$*" in --querytags) echo PAYLOADSHA256; exit 0 ;; '
               '*SOURCERPM*) ;; *) exit 0 ;; esac\n'
               'for last; do :; done\ncase "$(basename "$last")" in\n'
               + "".join(f"{name}) printf '%s\\n' '{src}' ;;\n" for name, src in SOURCES.items())
               + "*) exit 1 ;;\nesac",
    }
    for name, body in stubs.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    # The interpreter running the tests has PyYAML; the script calls `python3`.
    (bin_dir / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (bin_dir / "python3").chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")

    def run(tree, staged, *flags):
        for directory, names in (("repo/build-chain", tree), ("staged", staged)):
            shutil.rmtree(tmp_path / directory, ignore_errors=True)
            (tmp_path / directory).mkdir(parents=True)
            for name in names:
                (tmp_path / directory / name).write_text(f"bytes of {name}")
        result = subprocess.run(
            ["bash", str(SCRIPT), "--staged", str(tmp_path / "staged"),
             "--repo", str(tmp_path / "repo"), "--subdir", "build-chain", *flags],
            capture_output=True, text=True, env=env, cwd=tmp_path)
        left = {p.name: p.read_text() for p in (tmp_path / "repo").rglob("*.rpm")}
        return result, left

    return run


def flags(prefix, order):
    return ("--evict-sources-for", prefix, "--build-order", str(ROOT / order))


@pytest.mark.parametrize("cell,wave,own,other", [
    (GNOME, "gnome-shell-50.0-5.el10.aarch64.rpm", GNOME_RPMS, XFCE_RPMS),
    (XFCE, "xfdesktop-4.21.1-2.el10.aarch64.rpm", XFCE_RPMS, GNOME_RPMS),
])
def test_a_mixed_tree_loses_only_the_other_family(publish, cell, wave, own, other):
    result, left = publish(own | other, [wave], *flags(*cell))
    assert result.returncode == 0, result.stderr
    assert set(left) == own | {wave}
    assert f"evicted {len(other)} RPM(s)" in result.stdout
    assert f"repo already holds {len(own)}" in result.stdout


def test_a_prefix_that_has_not_opted_in_is_unchanged(publish):
    tree = GNOME_RPMS | XFCE_RPMS
    result, left = publish(tree, ["gnome-shell-50.0-5.el10.aarch64.rpm"],
                           *flags("gnome50/10-stream-x86_64", "build-order.yml"))
    assert result.returncode == 0, result.stderr
    assert {n: left[n] for n in tree} == {n: f"bytes of {n}" for n in tree}
    assert "evict" not in result.stdout


def test_an_unlisted_source_is_kept_and_reported(publish):
    """Only what a reviewer saw is dropped, even outside the build order."""
    mystery = "mystery-1-1.el10.aarch64.rpm"
    result, left = publish({mystery}, ["gnome-shell-50.0-5.el10.aarch64.rpm"], *flags(*GNOME))
    assert result.returncode == 0, result.stderr
    assert mystery in left
    assert "::warning::" in result.stdout and "mystery" in result.stdout


@pytest.mark.parametrize("tree,staged,message", [
    # A wave from outside the build order would mix the prefix again.
    (GNOME_RPMS | XFCE_RPMS, "xfdesktop-4.21.1-2.el10.aarch64.rpm", "not in the build order"),
    # An RPM whose source cannot be read is never guessed about.
    (XFCE_RPMS | {"broken-1-1.el10.aarch64.rpm"}, "gnome-shell-50.0-5.el10.aarch64.rpm", "cannot read"),
])
def test_a_refusal_evicts_nothing(publish, tree, staged, message):
    result, left = publish(tree, [staged], *flags(*GNOME))
    assert result.returncode != 0
    assert message in result.stderr
    assert set(left) == set(tree)


def test_a_listed_source_that_the_build_order_builds_is_refused(publish):
    result, left = publish(XFCE_RPMS, ["xfdesktop-4.21.1-2.el10.aarch64.rpm"],
                           *flags(GNOME[0], XFCE[1]))
    assert result.returncode != 0
    assert "the build order builds" in result.stderr
    assert set(left) == XFCE_RPMS


def test_the_prefix_needs_its_build_order(publish):
    result, _ = publish(XFCE_RPMS, ["xfdesktop-4.21.1-2.el10.aarch64.rpm"],
                        "--evict-sources-for", GNOME[0])
    assert result.returncode == 2


def test_the_manifest_only_names_real_prefixes_and_other_families_sources():
    cells = {c["r2_path"]: c for c in yaml.safe_load(
        (ROOT / "manifests" / "package-builds.yaml").read_text())["native_builds"] if c.get("r2_path")}
    prefixes = yaml.safe_load(MANIFEST.read_text())["prefixes"]
    assert set(prefixes) == {GNOME[0], XFCE[0]}
    for prefix, entry in prefixes.items():
        order = yaml.safe_load((ROOT / cells[prefix]["manifest"]).read_text())
        own = {Path(p["path"]).name for t in order["tiers"] for p in t["packages"] if "path" in p}
        assert entry["reason"]
        assert entry["sources"] == sorted(set(entry["sources"]))
        assert not own & set(entry["sources"])


def test_the_build_chain_publisher_passes_its_own_prefix_and_build_order():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/publish-build-chain-rpms.yml").read_text())
    step = next(s for s in workflow["jobs"]["publish"]["steps"] if s.get("name") == "Sign and index")
    assert '--evict-sources-for "${MATRIX_R2_PATH}" --build-order "${MATRIX_MANIFEST}"' in step["run"]
    assert step["env"] == {"MATRIX_R2_PATH": "${{ matrix.r2_path }}",
                           "MATRIX_MANIFEST": "${{ matrix.manifest }}"}
