"""Pantheon for stingray (Ubuntu stonking), tunaos-packages#1644.

stingray consumes the ubuntu-rolling target. Peers are rebuilt in each cell,
so the set publishes in waves, as grouper's did. The first wave is every
package of grouper's set that build-depends on no other package of the set.
The next four need a first-wave sibling to install. The third needs only
packages the first two waves publish, so it takes them from the served index.
The fourth is the panel and the session, from the index too; the panel's
plugins follow once libwingpanel-9-dev is served. The fifth, the last, is
those plugins, the applications menu, quick settings, mail, the wallpapers and
touchegg.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402
from tideforge_compiler import cell_peers  # noqa: E402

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
# These built their siblings as peers until the first wave was served.
SECOND_WAVE = (
    "io.elementary.dock",
    "io.elementary.greeter",
    "io.elementary.notifications",
    "pantheon-wayland-1",
)
SETTINGS_PLUGS = tuple(
    f"io.elementary.settings.{plug}"
    for plug in (
        "bluetooth", "datetime", "desktop", "display", "keyboard", "locale", "mouse-touchpad",
        "network", "power", "sound", "system", "useraccounts",
    )
)
THIRD_WAVE = (
    *SETTINGS_PLUGS,
    "io.elementary.initial-setup",
    "io.elementary.portals",
    "pantheon-agent-polkit",
)
FOURTH_WAVE = ("io.elementary.session-settings", "io.elementary.wingpanel")
PANEL_PLUGS = tuple(
    f"io.elementary.panel.{plug}"
    for plug in (
        "bluetooth", "datetime", "keyboard", "network", "nightlight",
        "notifications", "power", "sound",
    )
)
FIFTH_WAVE = (
    *PANEL_PLUGS,
    "io.elementary.applications-menu",
    "io.elementary.quick-settings",
    "io.elementary.mail",
    "elementary-wallpapers",
    "touchegg",
)


def recipe(name: str) -> dict:
    return tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")


def test_each_upstream_packaging_suite_is_the_targets_suite():
    for target, suite in tideforge.UPSTREAM_PACKAGING_SUITES.items():
        assert FACTORY["targets"][target]["suites"] == [suite]


@pytest.mark.parametrize("name", (*FIRST_WAVE, *SECOND_WAVE, *THIRD_WAVE, *FOURTH_WAVE, *FIFTH_WAVE))
@pytest.mark.parametrize("target,suite", [("ubuntu", "resolute"), ("ubuntu-rolling", "stonking")])
def test_the_recipe_renders_for_the_suite_it_builds_on(name, target, suite):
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


def test_the_index_the_later_waves_build_against_is_declared():
    """Both arches read the one flat repo the publisher writes."""
    rolling = FACTORY["targets"]["ubuntu-rolling"]
    url = "https://repo.tunaos.org/tideforge/ubuntu-rolling/"
    assert rolling["published_index"] == {"amd64": url, "arm64": url}
    assert "published_index_pending" not in rolling


# pantheon-wayland 9.0.0 moves the library to libpantheon-wayland.so.9, so what
# links it rebuilds against the peer until the new library is served (#1662).
WAYLAND_CONSUMERS = (
    "io.elementary.initial-setup",
    "io.elementary.portals",
    "io.elementary.settings.display",
    "pantheon-agent-polkit",
)


@pytest.mark.parametrize("name", WAYLAND_CONSUMERS)
def test_what_links_pantheon_wayland_builds_against_the_new_one(name):
    package = recipe(name)
    path = ROOT / "packages" / name / "package.yaml"
    for target in ("ubuntu", "ubuntu-rolling"):
        assert tideforge.cell_peer_recipes(path, target) == [
            ROOT / "packages/pantheon-wayland-1/package.yaml"
        ]
    # A rebuild of a published version needs a new release to replace it.
    if name != "io.elementary.settings.display":
        assert package["release"] == "tuna2"


def test_the_pantheon_wayland_recipe_ships_the_library_of_its_soname():
    package = recipe("pantheon-wayland-1")
    assert package["version"] == "9.0.0"
    assert package["files"]["common"] == ["usr/lib/*/libpantheon-wayland.so.9*"]


@pytest.mark.parametrize(
    "name",
    [n for n in (*SECOND_WAVE, *THIRD_WAVE, *FOURTH_WAVE, *FIFTH_WAVE) if n not in WAYLAND_CONSUMERS],
)
def test_the_later_waves_take_their_siblings_from_the_index(name):
    package = recipe(name)
    for target in ("ubuntu", "ubuntu-rolling"):
        assert not cell_peers(package, target)


def test_desktop_plug_packaging_finds_stonkings_gexiv2():
    """The same rename as settings-daemon's, in the plug's src/meson.build."""
    package = recipe("io.elementary.settings.desktop")
    patches = "".join(
        (ROOT / patch["path"]).read_text(encoding="utf-8")
        for patch in package["outputs"]["deb"]["upstream_packaging"].get("patches", [])
    )
    added = [line[1:].strip() for line in patches.splitlines() if line.startswith("+") and line[1:2] != "+"]
    assert "execute_before_dh_auto_configure:" in added
    assert any("dependency('gexiv2-0.16', 'gexiv2')" in line and "src/meson.build" in line for line in added)
    assert package["release"] == "tuna2"


def test_greeter_packaging_accepts_stonkings_mutter():
    """Upstream's Build-Depends lists libmutter 13 to 18; stonking has 51 only."""
    package = recipe("io.elementary.greeter")
    patches = "".join(
        (ROOT / patch["path"]).read_text(encoding="utf-8")
        for patch in package["outputs"]["deb"]["upstream_packaging"]["patches"]
    )
    added = [line[1:].strip() for line in patches.splitlines() if line.startswith("+") and line[1:2] != "+"]
    # After 18, so that resolute keeps resolving to libmutter-18-dev.
    assert any("libmutter-18-dev | libmutter-51-dev |" in line for line in added)
    assert package["release"] == "tuna3"


def test_wingpanel_packaging_builds_against_stonkings_mutter():
    """The pinned snapshot stops at mutter 50 and stonking has 51 only, so the
    deb build applies the upstream commit the openSUSE RPM does."""
    package = recipe("io.elementary.wingpanel")
    patches = "".join(
        (ROOT / patch["path"]).read_text(encoding="utf-8")
        for patch in package["outputs"]["deb"]["upstream_packaging"]["patches"]
    )
    added = [line[1:].strip() for line in patches.splitlines() if line.startswith("+") and line[1:2] != "+"]
    # After 18, so that resolute keeps resolving to libmutter-18-dev.
    assert any("libmutter-18-dev | libmutter-51-dev |" in line for line in added)
    assert "execute_before_dh_auto_configure:" in added
    # Only where mutter 51 is: resolute builds the snapshot unchanged.
    assert any(
        line.startswith("if pkg-config --exists libmutter-51;")
        and "< patches/wingpanel-mutter51.patch" in line
        for line in added
    )
    [mutter51] = [s for s in package["sources"] if s["destination"] == "patches/wingpanel-mutter51.patch"]
    assert set(mutter51["targets"]) == {"opensuse-tumbleweed", "ubuntu", "ubuntu-rolling"}
    assert package["release"] == "tuna1"


@pytest.mark.parametrize(
    "change",
    [{"destination": "debian/rules"}, {"destination": "./debian/x"}, {"extract": True}],
)
def test_an_auxiliary_deb_source_is_one_file_outside_debian(change, capsys):
    """debian/ comes from the packaging archive and the recipe's patches only."""
    package = recipe("io.elementary.wingpanel")
    package["sources"][1].update(change)
    with pytest.raises(SystemExit):
        tideforge.validate(package, "ubuntu-rolling")
    assert "packaging" in capsys.readouterr().err
