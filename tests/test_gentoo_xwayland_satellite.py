"""xwayland-satellite's gentoo target ships the GURU ebuild vendored from gui-apps (#1714).

::gentoo has no xwayland-satellite, and GURU is admitted only for gui-wm/niri,
so the recipe carries a pinned copy of the ebuild in this repo's own overlay.
These pin what a build depends on: the atom and version guppy installs, the
amd64 keyword, that the ebuild's crate tarball is a pinned source under the
name it uses, and that the recorded origin is there.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import tideforge  # noqa: E402

RECIPE = yaml.safe_load(
    (ROOT / "packages" / "xwayland-satellite" / "package.yaml").read_text(encoding="utf-8")
)
EBUILD = "gui-apps/xwayland-satellite/xwayland-satellite-0.8.3.ebuild"
PIN = "c57c34cbb23645f40d9a927d674c1c22b0f645d3"


def test_the_recipe_declares_an_amd64_only_gentoo_target():
    assert "gentoo" in RECIPE["targets"]
    assert RECIPE["outputs"]["gpkg"]["category"] == "gui-apps"
    assert RECIPE["outputs"]["gpkg"]["ebuild"] == "gentoo/xwayland-satellite.ebuild"
    assert tideforge.load_targets()["gentoo"]["architectures"] == ["amd64"]


def test_overlay_carries_the_vendored_ebuild_for_a_stable_amd64_stage3():
    rendered = tideforge.render(RECIPE, "gentoo")
    ebuild = rendered[EBUILD]
    assert ebuild == (
        ROOT / "packages/xwayland-satellite/gentoo/xwayland-satellite.ebuild"
    ).read_text(encoding="utf-8")
    assert 'KEYWORDS="amd64"' in ebuild and "~amd64" not in ebuild
    assert "IUSE=\"fontconfig +systemd\"" in ebuild


def test_every_distfile_the_ebuild_fetches_is_a_pinned_source():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    names = {
        tideforge.gentoo_distfile(RECIPE, source, index)
        for index, source in enumerate(tideforge.source_entries(RECIPE, "gentoo"))
    }
    assert "xwayland-satellite-0.8.3-v0.8.3.tar.gz" in names
    assert "-> ${P}-v${PV}.tar.gz" in ebuild
    # cargo.eclass finds the crates by the file name the ebuild's DEPS_URI gives.
    assert "xwayland-satellite-0.8.3-crates.tar.xz" in names
    assert "${P}-crates.tar.xz" in ebuild


def test_other_targets_do_not_see_the_crate_tarball():
    for target in set(RECIPE["targets"]) - {"gentoo"}:
        urls = [source["url"] for source in tideforge.source_entries(RECIPE, target)]
        assert not [url for url in urls if "crates.tar" in url], target


def test_the_guru_origin_pin_and_changes_are_recorded():
    record = (ROOT / "packages/xwayland-satellite/gentoo/README.md").read_text(encoding="utf-8")
    assert "https://github.com/gentoo/guru" in record and PIN in record
    assert "xwayland-satellite-0.8.3-r1.ebuild" in record


def test_the_runtime_dependencies_the_binary_needs_are_in_the_ebuild():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    # The binary spawns Xwayland, which no soname reveals.
    depend = re.search(r'^DEPEND="(.*?)^"', ebuild, re.DOTALL | re.MULTILINE).group(1)
    assert "x11-base/xwayland" in depend
    assert re.search(r'^RDEPEND="\s*\$\{DEPEND\}', ebuild, re.MULTILINE)


def test_a_vendored_ebuild_is_rejected_when_the_file_is_missing():
    recipe = dict(RECIPE, outputs={"gpkg": {"category": "gui-apps", "ebuild": "gentoo/nope.ebuild"}})
    with pytest.raises(SystemExit):
        tideforge.render(recipe, "gentoo")
