"""Pantheon's mail client, wallpapers and gesture daemon (tunaos-packages#1643)."""
import hashlib
from pathlib import Path

import pytest

from scripts import tideforge

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    recipe = tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")
    tideforge.validate(recipe, "ubuntu")
    tideforge.validate(recipe, "ubuntu-rolling")
    assert recipe["targets"] == ["ubuntu", "ubuntu-rolling"]
    assert recipe["outputs"]["deb"]["upstream_packaging"]["suite"] == "resolute"
    return recipe


@pytest.mark.parametrize(
    ("name", "repository", "version", "license_", "payload"),
    [
        ("io.elementary.mail", "elementary/mail", "8.0.2", "GPL-3.0-or-later",
         "/usr/bin/io.elementary.mail"),
        ("elementary-wallpapers", "elementary/wallpapers", "8.0.0",
         "CC-BY-SA-4.0 AND CC0-1.0 AND GPL-3.0-or-later AND LicenseRef-Pexels "
         "AND LicenseRef-Unsplash",
         "/usr/share/backgrounds/elementaryos-default"),
        ("touchegg", "JoseExposito/touchegg", "2.0.18", "GPL-3.0-or-later",
         "/usr/lib/systemd/system/touchegg.service"),
    ],
)
def test_app_is_built_from_the_release_tag_for_both_ubuntus(name, repository, version, license_, payload):
    recipe = load(name)
    assert recipe["version"] == version
    assert recipe["license"] == license_
    assert recipe["source"]["url"] == (
        f"https://github.com/{repository}/archive/refs/tags/{version}.tar.gz"
    )
    assert payload in recipe["verify"]["smoke"]


def test_touchegg_patches_only_upstreams_own_packaging():
    upstream = load("touchegg")["outputs"]["deb"]["upstream_packaging"]
    text = ""
    for patch in upstream["patches"]:
        data = (ROOT / patch["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == patch["sha256"]
        text += data.decode()
    # Without systemd.pc, CMake has nowhere to install the daemon's unit.
    assert "systemd-dev" in text
    # resolute's CMake 4 refuses cmake_minimum_required(VERSION 3.0.0).
    assert "-DCMAKE_POLICY_VERSION_MINIMUM=3.5" in text
