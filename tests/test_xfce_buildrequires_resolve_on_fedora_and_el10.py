"""Three XFCE specs name build dependencies in a way both targets provide.

Fedora calls the packages wlr-protocols-devel and Thunar-devel; our EL10 stack
calls them wlr-protocols and thunar-devel. The Hummingbird buildroot is Fedora
44, so the EL10 names could not resolve there (publish run 51335185694, #1308).
Both ship the same .pc files, so the specs ask for those.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
XFCE = ROOT / "src" / "xfce-wayland"
NEEDS = [("xfce4-settings", "wlr-protocols", "wlr-protocols", "wlr-protocols"),
         ("xfce4-power-manager", "wlr-protocols", "wlr-protocols", "wlr-protocols"),
         ("xfdesktop", "thunarx-3", "thunar-devel", "thunar")]


@pytest.mark.parametrize(("package", "module", "old_name", "provider"), NEEDS)
def test_the_spec_asks_for_the_pc_file_our_own_package_ships(package, module, old_name, provider):
    spec = (XFCE / package / f"{package}.spec").read_text()
    requires = re.findall(r"^BuildRequires:\s*(\S+)", spec, re.M)
    assert f"pkgconfig({module})" in requires
    assert old_name not in requires
    assert f"pkgconfig/{module}.pc" in (XFCE / provider / f"{provider}.spec").read_text()


@pytest.mark.parametrize(("package", "module", "old_name", "provider"), NEEDS)
def test_el10_still_builds_the_provider_first(package, module, old_name, provider):
    tiers = yaml.safe_load((ROOT / "build-order-xfce.yml").read_text())["tiers"]
    position = {entry["path"].rsplit("/", 1)[-1]: index
                for index, tier in enumerate(tiers) for entry in tier["packages"]}
    assert position[provider] < position[package]


# meson.build minimums of the pinned tarballs that Fedora 44 does not meet: it
# serves libxfce4util 4.20.1, libxfce4ui 4.20.2 and libxfce4windowing 4.20.4.
FLOORS = [("xfce4-session", "libxfce4util", "4.21.0"),
          ("xfce4-session", "libxfce4ui", "4.21.0"),
          ("xfce4-settings", "libxfce4ui", "4.21.9"),
          ("xfce4-power-manager", "libxfce4ui", "4.21.0"),
          ("xfdesktop", "libxfce4ui", "4.21.0"),
          ("xfdesktop", "libxfce4windowing", "4.20.6"),
          ("xfce4-panel", "libxfce4ui", "4.21.8"),
          ("xfce4-panel", "libxfce4windowing", "4.20.6")]


def release(version: str) -> tuple[int, ...]:
    return tuple(map(int, version.split(".")))


@pytest.mark.parametrize(("package", "provider", "minimum"), FLOORS)
def test_the_spec_declares_the_meson_minimum_our_provider_meets(package, provider, minimum):
    """meson reads the floor too late: dnf must already pick a new enough build."""
    spec = (XFCE / package / f"{package}.spec").read_text()
    assert re.search(rf"^BuildRequires:\s*{provider}-devel >= {re.escape(minimum)}$", spec, re.M)
    ours = (XFCE / provider / f"{provider}.spec").read_text()
    assert release(re.search(r"^Version:\s*(\S+)", ours, re.M)[1]) >= release(minimum)
    test_el10_still_builds_the_provider_first(package, None, None, provider)
