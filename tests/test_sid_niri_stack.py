"""The Niri Debian queue and recipe describe the Debian Sid closure.

The queue used to carry `suite: trixie` although the `debian` target builds in
debian:sid and publishes to tideforge/debian-sid.  That drift is invisible to
the generic queue validator: trixie is a valid suite, so nothing flagged the
wrong buildroot until the Sid index stayed empty (#1271).  Pin the two facts
this change adds: the suite follows the target contract, and the X11 companion
is part of the Sid stack with a real smoke check.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_niri_debian_queue_uses_the_debian_target_suite() -> None:
    factory = _load(ROOT / "manifests" / "package-factory.yaml")
    queues = _load(ROOT / "manifests" / "target-queues" / "niri.yaml")
    debian_target = factory["targets"]["debian"]
    debian_queue = queues["queues"]["debian"]

    assert debian_target["suites"] == [debian_queue["suite"]]
    assert debian_queue["suite"] == "sid"
    assert "xwayland-satellite" in debian_queue["roots"]
    assert "niri-session-smoke" in debian_queue["gates"]


def test_xwayland_satellite_is_a_sid_recipe_with_session_smoke() -> None:
    recipe = _load(ROOT / "packages" / "xwayland-satellite" / "package.yaml")
    tree = _load(ROOT / "manifests" / "dependency-trees" / "niri.yaml")

    assert recipe["name"] == "xwayland-satellite"
    assert recipe["targets"] == ["debian", "trixie", "gentoo"]
    assert recipe["source"]["sha256"] == (
        "8b32873d7d740143ce9efa3cfb43c17d0176b89d2e8ffaa497db709f154fc478"
    )
    assert recipe["dependencies"]["runtime"]["targets"]["debian"] == ["xwayland"]
    assert "xwayland-satellite" in recipe["verify"]["smoke"]
    assert "xwayland-satellite" in tree["nodes"]


@pytest.mark.parametrize(
    ("targets", "libraries"),
    [
        (("debian", "ubuntu", "trixie"), {"libseat1", "libwayland-server0", "libegl1"}),
        (("el10", "eln", "alma10", "alma10-kitten"), {"libseat", "libwayland-server", "mesa-libEGL"}),
        (("opensuse-tumbleweed",), {"libseat1", "libwayland-server0", "Mesa-libEGL1"}),
        (("arch",), {"seatd", "wayland", "libglvnd"}),
    ],
)
def test_niri_declares_the_libraries_it_opens_with_dlopen(targets, libraries) -> None:
    runtime = _load(ROOT / "packages" / "niri" / "package.yaml")["dependencies"]["runtime"]

    for target in targets:
        assert libraries <= set(runtime["targets"][target]), target


def test_every_niri_target_has_its_dlopen_libraries_pinned() -> None:
    recipe = _load(ROOT / "packages" / "niri" / "package.yaml")
    [cases] = [
        mark.args[1]
        for mark in test_niri_declares_the_libraries_it_opens_with_dlopen.pytestmark
        if mark.name == "parametrize"
    ]

    # gentoo's dependencies are in its vendored ebuild, which
    # test_gentoo_vendored_ebuild.py checks for the same libraries.
    covered = {target for targets, _ in cases for target in targets}
    assert covered == set(recipe["targets"]) - {"gentoo"}


def test_niri_applies_the_libdisplay_info_0_4_backport() -> None:
    """niri 26.04's locked crate refuses libdisplay-info >= 0.4, which Arch ships."""
    recipe = _load(ROOT / "packages" / "niri" / "package.yaml")
    [patch] = [
        source
        for source in recipe.get("sources", [])
        if source.get("filename") == "niri-libdisplay-info-0.4.patch"
    ]

    assert re.fullmatch(r"[0-9a-f]{64}", patch["sha256"])
    # Every recipe-built target needs it (gentoo's ebuild holds libdisplay-info
    # below 0.4 instead), and the archive extractor must leave it alone.
    assert patch["extract"] is False
    assert "targets" not in patch
    assert f"patch -p1 < {patch['destination']}" in recipe["build"]["prepare"]
    # The patch updates Cargo.lock too, so the build must stay --locked.
    assert recipe["build"].get("cargo_locked", True) is not False
    # Arch gets patch(1) from base-devel; the other targets must declare it.
    for target, packages in recipe["dependencies"]["build"]["targets"].items():
        assert target == "arch" or "patch" in packages, target
