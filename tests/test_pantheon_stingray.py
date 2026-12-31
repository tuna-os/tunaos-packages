"""Pantheon for stingray (Ubuntu stonking), tunaos-packages#1644.

stingray consumes the ubuntu-rolling target. It has no published index yet and
a peer cannot have peers, so the set publishes in waves, as grouper's did. The
first wave is every package of grouper's set that build-depends on no other
package of the set.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402

FACTORY = yaml.safe_load((ROOT / "manifests" / "package-factory.yaml").read_text(encoding="utf-8"))
FIRST_WAVE = (
    "elementary-default-settings",
    "gala",
    "io.elementary.bluetooth-daemon",
    "io.elementary.settings",
    "io.elementary.settings-daemon",
    "io.elementary.stylesheet",
    "io.elementary.tasks",
    "io.elementary.terminal",
    "maya-calendar",
    "pantheon-files",
    "pantheon-photos",
)


def recipe(name: str) -> dict:
    return tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")


def test_each_upstream_packaging_suite_is_the_targets_suite():
    for target, suite in tideforge.UPSTREAM_PACKAGING_SUITES.items():
        assert FACTORY["targets"][target]["suites"] == [suite]


@pytest.mark.parametrize("name", FIRST_WAVE)
@pytest.mark.parametrize("target,suite", [("ubuntu", "resolute"), ("ubuntu-rolling", "stonking")])
def test_the_first_wave_renders_for_the_suite_it_builds_on(name, target, suite):
    package = recipe(name)
    tideforge.validate(package, target)
    changelog = tideforge.render(package, target)["native-changelog"]
    assert changelog.splitlines()[0].endswith(f" {suite}; urgency=medium")
    assert f"for Ubuntu {suite} " in changelog


def test_gala_packaging_builds_against_stonkings_mutter():
    """stonking has libmutter-51 only, and gala's meson needs glycin-2 with it;
    upstream's packaging names neither."""
    package = recipe("gala")
    patches = "".join(
        (ROOT / patch["path"]).read_text(encoding="utf-8")
        for patch in package["outputs"]["deb"]["upstream_packaging"]["patches"]
    )
    added = [line[1:].strip() for line in patches.splitlines() if line.startswith("+") and line[1:2] != "+"]
    assert "libglycin-2-dev," in added
    # Both the Build-Depends and libgala-dev's Depends.
    assert sum("libmutter-51-dev" in line for line in added) == 2
    assert package["release"] == "tuna2"


def test_settings_daemon_packaging_finds_stonkings_gexiv2():
    """stonking's libgexiv2-dev ships only gexiv2-0.16.pc and .vapi; upstream's
    meson.build asks for gexiv2, which is all resolute has."""
    package = recipe("io.elementary.settings-daemon")
    patches = "".join(
        (ROOT / patch["path"]).read_text(encoding="utf-8")
        for patch in package["outputs"]["deb"]["upstream_packaging"]["patches"]
    )
    added = [line[1:].strip() for line in patches.splitlines() if line.startswith("+") and line[1:2] != "+"]
    assert "execute_before_dh_auto_configure:" in added
    assert any("dependency('gexiv2-0.16', 'gexiv2')" in line and "meson.build" in line for line in added)
    assert package["release"] == "tuna2"
