"""niri's gentoo target ships the GURU ebuild admitted in #1697.

niri builds with cargo, which the ebuild generator does not cover, so the
recipe vendors the pinned GURU ebuild and the renderer places it into the
overlay. These pin the parts a build depends on: the path and revision, the
amd64 keyword, and that every file the ebuild fetches or applies is there
under the name it uses.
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

RECIPE = yaml.safe_load((ROOT / "packages" / "niri" / "package.yaml").read_text(encoding="utf-8"))
EBUILD = "gui-wm/niri/niri-26.04-r1.ebuild"
PIN = "34f5a76451f7cf535ac19e98835dc2a896b7c0e0"


def test_overlay_carries_the_vendored_ebuild_and_its_patches():
    rendered = tideforge.render(RECIPE, "gentoo")
    ebuild = rendered[EBUILD]
    assert ebuild == (ROOT / "packages/niri/gentoo/niri.ebuild").read_text(encoding="utf-8")
    assert 'KEYWORDS="amd64"' in ebuild
    patches = set(re.findall(r'"\$\{FILESDIR\}[/"]+([^"\s]+\.patch)', ebuild))
    assert len(patches) == 4
    for patch in patches:
        name = patch.replace("${PN}", "niri")
        assert rendered[f"gui-wm/niri/files/{name}"]


def test_the_ebuild_depends_on_the_libraries_niri_opens_with_dlopen():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    depend = re.search(r'^DEPEND="(.*?)^"', ebuild, re.DOTALL | re.MULTILINE).group(1).split()
    # libwayland-server, libEGL and libseat (#1271); RDEPEND includes DEPEND.
    assert {"dev-libs/wayland", "media-libs/mesa", "sys-auth/seatd:="} <= set(depend)
    assert re.search(r'^RDEPEND="\s*\$\{DEPEND\}', ebuild, re.MULTILINE)


def test_every_distfile_the_ebuild_fetches_is_a_pinned_source():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    names = {
        tideforge.gentoo_distfile(RECIPE, source, index)
        for index, source in enumerate(tideforge.source_entries(RECIPE, "gentoo"))
    }
    assert "niri-26.04-v26.04.tar.gz" in names
    assert "-> ${P}-v${PV}.tar.gz" in ebuild
    assert "niri-26.04-vendored-dependencies.tar.xz" in names
    crates = re.search(r'CRATES="(.*?)"', ebuild, re.DOTALL).group(1).split()
    assert {crate.replace("@", "-") + ".crate" for crate in crates} <= names


def test_other_targets_do_not_see_the_gentoo_sources():
    for target in set(RECIPE["targets"]) - {"gentoo"}:
        names = [source["url"] for source in tideforge.source_entries(RECIPE, target)]
        assert not [url for url in names if ".crate" in url or "vendored" in url], target


def test_the_guru_origin_and_pin_are_recorded():
    record = (ROOT / "packages/niri/gentoo/README.md").read_text(encoding="utf-8")
    assert "https://github.com/gentoo/guru" in record and PIN in record


def test_a_cargo_recipe_without_a_vendored_ebuild_still_fails():
    recipe = dict(RECIPE, outputs={"gpkg": {"category": "gui-wm"}})
    with pytest.raises(SystemExit):
        tideforge.render(recipe, "gentoo")
