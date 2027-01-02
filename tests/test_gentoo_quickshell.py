"""quickshell's gentoo target ships the GURU ebuild vendored from gui-apps (#1714).

::gentoo has no quickshell, and GURU is admitted only for gui-wm/niri, so the
recipe carries a pinned copy of the ebuild and its patch in this repo's own
overlay. These pin what a build depends on: the atom and version guppy
installs, the amd64 keyword, the distfile name, the patch the ebuild applies,
that nothing needs a ~amd64 package from ::gentoo, and the recorded origin.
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
    (ROOT / "packages" / "quickshell" / "package.yaml").read_text(encoding="utf-8")
)
EBUILD = "gui-apps/quickshell/quickshell-0.3.2.ebuild"
PATCH = "quickshell-0.3.0-strict-aliasing.patch"
PIN = "15ba8bebd564c35c87e037cdc95053027a68a9f9"


def test_the_recipe_declares_an_amd64_only_gentoo_target():
    assert "gentoo" in RECIPE["targets"]
    assert RECIPE["outputs"]["gpkg"]["category"] == "gui-apps"
    assert RECIPE["outputs"]["gpkg"]["ebuild"] == "gentoo/quickshell.ebuild"
    assert tideforge.load_targets()["gentoo"]["architectures"] == ["amd64"]


def test_overlay_carries_the_vendored_ebuild_and_its_patch():
    rendered = tideforge.render(RECIPE, "gentoo")
    ebuild = rendered[EBUILD]
    assert ebuild == (ROOT / "packages/quickshell/gentoo/quickshell.ebuild").read_text(
        encoding="utf-8"
    )
    assert 'KEYWORDS="amd64"' in ebuild and "~amd64" not in ebuild
    assert f'"${{FILESDIR}}/{PATCH.replace("quickshell", "${PN}", 1)}"' in ebuild
    assert rendered[f"gui-apps/quickshell/files/{PATCH}"] == (
        ROOT / "packages/quickshell/gentoo/files" / PATCH
    ).read_text(encoding="utf-8")


def test_the_primary_source_is_saved_under_the_factory_distfile_name():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    names = {
        tideforge.gentoo_distfile(RECIPE, source, index)
        for index, source in enumerate(tideforge.source_entries(RECIPE, "gentoo"))
    }
    assert names == {"quickshell-0.3.2-v0.3.2.tar.gz"}
    assert "-> ${P}-v${PV}.tar.gz" in ebuild


def test_no_dependency_needs_a_testing_package_from_gentoo():
    ebuild = tideforge.render(RECIPE, "gentoo")[EBUILD]
    # dev-cpp/cpptrace is ~amd64 in ::gentoo, as is its dev-libs/libdwarf, so
    # the stable stage3 could not resolve it. The crash handler is opt-in.
    iuse = re.search(r'^IUSE="(.*?)"', ebuild, re.DOTALL | re.MULTILINE).group(1).split()
    assert "crash-handler" in iuse and "+crash-handler" not in iuse


def test_the_gentoo_build_does_not_reach_the_other_targets():
    assert tideforge.render(RECIPE, "el10")
    assert not [
        key for key in tideforge.render(RECIPE, "el10") if key.endswith(".ebuild")
    ]


def test_the_guru_origin_pin_and_changes_are_recorded():
    record = (ROOT / "packages/quickshell/gentoo/README.md").read_text(encoding="utf-8")
    assert "https://github.com/gentoo/guru" in record and PIN in record
    assert "quickshell-0.3.2.ebuild" in record and PATCH in record
    assert "crash-handler" in record


def test_a_vendored_ebuild_is_rejected_when_the_file_is_missing():
    recipe = dict(RECIPE, outputs={"gpkg": {"category": "gui-apps", "ebuild": "gentoo/nope.ebuild"}})
    with pytest.raises(SystemExit):
        tideforge.render(recipe, "gentoo")


def test_the_recipes_license_has_a_gentoo_mapping_so_validate_accepts_it():
    assert tideforge.gentoo_license(RECIPE["license"]) == "LGPL-3+"


def test_the_onlydeps_step_ignores_built_slot_operator_deps():
    """qtbase[vulkan] rebuilds the stage3's installed kde-frameworks, whose
    exact versions the tree no longer has; without this flag the resolver
    aborts before quickshell builds."""
    script = (ROOT / "scripts/gentoo-build-cell.sh").read_text()
    onlydeps = script[script.index("emerge --quiet-build --getbinpkg"):script.index("fail_step onlydeps")]
    assert "--ignore-built-slot-operator-deps=y" in onlydeps


def test_the_clean_install_ignores_built_slot_operator_deps_like_the_build():
    """The gpkg carries the same qtbase[vulkan] RDEPEND, and the fresh stage3
    holds the same kde-frameworks, so both emerge calls need the build flag."""
    script = (ROOT / "scripts/gentoo-clean-install.sh").read_text()
    calls = [ln for ln in script.splitlines() if "emerge " in ln and "--getbinpkg --usepkg" in ln]
    assert len(calls) == 2, calls
    for call in calls:
        assert "--ignore-built-slot-operator-deps=y" in call, call


def test_the_alma_cells_stay_mirrored_from_el10():
    """tests/test_alma_recipes.py requires every el10 recipe to keep both."""
    assert {"alma10", "alma10-kitten"} <= set(RECIPE["targets"])
