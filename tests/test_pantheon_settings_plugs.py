"""grouper:pantheon's Settings has its elementary panels (tunaos-packages#1643)."""
from pathlib import Path

import pytest

from scripts import tideforge

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("plug", "version", "license_"),
    [
        ("bluetooth", "8.0.2", "GPL-3.0-or-later AND LGPL-3.0-or-later"),
        ("mouse-touchpad", "9.0.0", "GPL-2.0-or-later"),
        ("power", "9.0.0", "GPL-2.0-or-later AND GPL-3.0-or-later"),
        ("sound", "8.0.3", "LGPL-3.0-or-later AND LGPL-2.0-or-later AND GPL-3.0-or-later"),
    ],
)
def test_settings_plug_is_built_from_the_release_tag_for_resolute(plug, version, license_):
    name = f"io.elementary.settings.{plug}"
    recipe = tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")
    tideforge.validate(recipe)
    assert recipe["targets"] == ["ubuntu"]
    assert recipe["version"] == version
    # From the source headers of the release tag.
    assert recipe["license"] == license_
    assert recipe["source"]["url"] == (
        f"https://github.com/elementary/settings-{plug}/archive/refs/tags/{version}.tar.gz"
    )
    assert recipe["outputs"]["deb"]["upstream_packaging"]["suite"] == "resolute"
    # The package is only useful if Switchboard finds a module to load.
    assert "/switchboard-3/" in recipe["verify"]["smoke"]
