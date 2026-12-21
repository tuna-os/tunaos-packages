import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    ("io.elementary.settings-daemon", "9.1.0"),
)

# Wingpanel stays pinned to 9eda202: moving it to cc641bc failed in resolute
# apt-get build-dep with "none of the choices are installable" on amd64 and
# arm64 (run 50898429309), tracked in #1196.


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
