import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    ("io.elementary.settings-daemon", "9.1.0"),
    ("io.elementary.wingpanel", "8.0.4+git20261208.f3db703"),
)
# Wingpanel's plugins: they need the wingpanel that has Wingpanel.ServerType.
PLUGINS = (
    ("io.elementary.applications-menu", "8.0.4+git20261218.31fb53c"),
    ("io.elementary.panel.bluetooth", "8.0.0+git20261210.c009a98"),
    ("io.elementary.panel.datetime", "2.4.2+git20261210.418dee4"),
    ("io.elementary.panel.keyboard", "2.4.2+git20260915.2d086e0"),
    ("io.elementary.panel.network", "8.0.1+git20261210.c267c47"),
    ("io.elementary.panel.nightlight", "2.1.3+git20261210.5027288"),
    ("io.elementary.panel.notifications", "7.1.1+git20261212.de9c26b"),
    ("io.elementary.panel.power", "8.0.2+git20260913.e05723d"),
    ("io.elementary.panel.sound", "8.0.3+git20261218.8cedd76"),
    ("io.elementary.quick-settings", "1.4.0+git20260922.fb721d4"),
)
WINGPANEL_FLOOR = "libwingpanel-9-dev (>= 8.0.4+git20261208)"
# package: (source commit, packaging commit) that work with gala 8.
PLUGIN_COMMITS_FOR_GALA_8 = {
    # Next source commit: 2ce4300 calls gala 9's DesktopIntegration methods.
    # Next packaging commit: 1769268 depends on gala (>= 9.0.0).
    "io.elementary.panel.keyboard": (
        "2d086e0177d7aa9a9e6aa4eb11fa7fb77c628c76",
        "c875de1a561e0e864d1d7fdf648c3a9e33ac159b",
    ),
    # Next source commit: d17362e uses gala 9's BrightnessManager.
    # Next packaging commit: 156e8d8 drops libnotify-dev, which e05723d needs.
    "io.elementary.panel.power": (
        "e05723d8cba82b596a5efc259b4e0d15ad9a2bc4",
        "40d0eb9a53c7e3ace6852e5b1549839535ebf9a9",
    ),
}
WINGPANEL_PACKAGING_FOR_GALA_8 = "dae52e0bf46b6cdbd33d117eaf17b16fc184d8f6"


def test_unpinned_pantheon_recipes_require_the_vala_backport():
    for package, version in PACKAGES + PLUGINS:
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
        if (package, version) in PLUGINS:
            assert any(f"+               {WINGPANEL_FLOOR}," in patch for patch in valac_patches), (
                f"{package} can build against a wingpanel without ServerType"
            )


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


def test_keyboard_and_power_commits_match_the_gala_series():
    gala = yaml.safe_load(
        (ROOT / "packages/gala/package.yaml").read_text(encoding="utf-8")
    )
    if not gala["version"].startswith("8."):
        return
    for package, (source, packaging) in PLUGIN_COMMITS_FOR_GALA_8.items():
        recipe = yaml.safe_load(
            (ROOT / "packages" / package / "package.yaml").read_text(encoding="utf-8")
        )
        upstream = recipe["outputs"]["deb"]["upstream_packaging"]
        assert upstream["snapshot"]["commit"] == source
        assert recipe["source"]["url"].endswith(f"/archive/{source}.tar.gz")
        assert [
            item["url"].rsplit("/", 1)[1]
            for item in recipe["sources"]
            if item["filename"] == upstream["debian_tree"]
        ] == [f"{packaging}.tar.gz"]
