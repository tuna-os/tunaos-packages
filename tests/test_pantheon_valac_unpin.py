import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    ("io.elementary.settings-daemon", "9.1.0"),
    ("io.elementary.wingpanel", "8.0.4+git20261208.f3db703"),
)
WINGPANEL_PACKAGING_FOR_GALA_8 = "dae52e0bf46b6cdbd33d117eaf17b16fc184d8f6"


def test_unpinned_pantheon_recipes_require_the_vala_backport():
    for package, version in PACKAGES:
        recipe_path = ROOT / "packages" / package / "package.yaml"
        recipe = yaml.safe_load(recipe_path.read_text(encoding="utf-8"))
        assert recipe["version"] == version

        patches = recipe["outputs"]["deb"]["upstream_packaging"]["patches"]
        valac_patches = []
        for item in patches:
            patch_path = ROOT / item["path"]
            patch = patch_path.read_text(encoding="utf-8")
            assert hashlib.sha256(patch_path.read_bytes()).hexdigest() == item["sha256"]
            if (
                "valac (>= 0.56.19)" in patch
                and "valac-0.56-vapi (>= 0.56.19)" in patch
            ):
                valac_patches.append(patch)
        assert valac_patches, f"{package} does not require the Vala backport"


def test_wingpanel_packaging_matches_the_gala_series():
    gala = yaml.safe_load(
        (ROOT / "packages/gala/package.yaml").read_text(encoding="utf-8")
    )
    wingpanel = yaml.safe_load(
        (ROOT / "packages/io.elementary.wingpanel/package.yaml").read_text(encoding="utf-8")
    )
    if gala["version"].startswith("8."):
        # The next packaging commit, b6c2c278, depends on gala (>= 9.0.0).
        # Other targets may add sources of their own, such as RPM-only patches.
        debian_tree = wingpanel["outputs"]["deb"]["upstream_packaging"]["debian_tree"]
        assert [
            source["url"]
            for source in wingpanel["sources"]
            if source["filename"] == debian_tree
        ] == [
            "https://github.com/elementary/wingpanel/archive/"
            f"{WINGPANEL_PACKAGING_FOR_GALA_8}.tar.gz"
        ]
