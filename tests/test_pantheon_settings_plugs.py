"""grouper:pantheon's Settings has its elementary panels (tunaos-packages#1643)."""
from pathlib import Path

import pytest

from scripts import tideforge

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("plug", "version"),
    [
        ("bluetooth", "8.0.2"),
        ("mouse-touchpad", "9.0.0"),
        ("power", "9.0.0"),
        ("sound", "8.0.3"),
    ],
)
def test_settings_plug_is_built_from_the_release_tag_for_resolute(plug, version):
    name = f"io.elementary.settings.{plug}"
    recipe = tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")
    tideforge.validate(recipe)
    assert recipe["targets"] == ["ubuntu"]
    assert recipe["version"] == version
    assert recipe["source"]["url"] == (
        f"https://github.com/elementary/settings-{plug}/archive/refs/tags/{version}.tar.gz"
    )
    assert recipe["outputs"]["deb"]["upstream_packaging"]["suite"] == "resolute"
    # The package is only useful if Switchboard finds a module to load.
    assert "/switchboard-3/" in recipe["verify"]["smoke"]
