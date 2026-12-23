import hashlib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    ("io.elementary.settings-daemon", "9.1.0"),
    ("io.elementary.wingpanel", "8.0.4+git20261216.b8c8d69"),
)
# Wingpanel's plugins: they need the wingpanel that has Wingpanel.ServerType.
PLUGINS = (
    ("io.elementary.applications-menu", "8.0.4+git20261218.31fb53c"),
    ("io.elementary.panel.bluetooth", "8.0.0+git20261210.c009a98"),
    ("io.elementary.panel.datetime", "2.4.2+git20261210.418dee4"),
    ("io.elementary.panel.keyboard", "2.4.2+git20261215.6e392db"),
    ("io.elementary.panel.network", "8.0.1+git20261210.c267c47"),
    ("io.elementary.panel.nightlight", "2.1.3+git20261210.5027288"),
    ("io.elementary.panel.notifications", "7.1.1+git20261212.de9c26b"),
    ("io.elementary.panel.power", "8.0.2+git20261213.a05fcca"),
    ("io.elementary.panel.sound", "8.0.3+git20261218.8cedd76"),
    ("io.elementary.quick-settings", "1.4.0+git20260922.fb721d4"),
)
WINGPANEL_FLOOR = "libwingpanel-9-dev (>= 8.0.4+git20261208)"
# gala 9 renamed its D-Bus interfaces from org.pantheon.gala to
# io.elementary.gala, and replaced io.elementary.gala.target with a service.
# package: (version, primary archive, packaging commit) that match gala 9.
GALA_9_SET = {
    "gala": (
        "9.0.0",
        "refs/tags/9.0.0",
        "6c819ddef54c4947f01861dc7aefe4d8145fa183",
    ),
    # Stops before 426ac8d, which changes the libwingpanel-9 soname from 8 to 0
    # and so needs a rebuild of every plugin in the same change.
    "io.elementary.wingpanel": (
        "8.0.4+git20261216.b8c8d69",
        "b8c8d69fd93d5b0b07f5432e1e77f069386759d6",
        "b6c2c278c9fb53116e215c2ea4c6837f8e9723f8",
    ),
    "io.elementary.panel.keyboard": (
        "2.4.2+git20261215.6e392db",
        "6e392db6865b75adaaa1fe8ef663f34460035398",
        "176926842d887e196e16e95eab0026b33b4ff752",
    ),
    "io.elementary.panel.power": (
        "8.0.2+git20261213.a05fcca",
        "a05fccab01492de8e3f938c92fe9c76e1ebea14c",
        "156e8d87750980d2cbcba873e2a90ff2807c25e1",
    ),
    "io.elementary.dock": (
        "9.0.0+git20261215.a035a72",
        "a035a7296f044b396c41447f843d5ac6b4da1113",
        "828f9a927eb30b8f323c49a4b2096cfae9ab8bd1",
    ),
    "io.elementary.portals": (
        "9.0.0",
        "refs/tags/9.0.0",
        "8b554d5af0ceac864eabe72534ad94ddcb33a3d9",
    ),
    "io.elementary.session-settings": (
        "9.1.0",
        "refs/tags/9.1.0",
        "95b0289ba681fc1496a7be6d0c119942730f2960",
    ),
}
# Upstream's packaging does not name gala 9 here, so a patch must.
GALA_9_FLOORS = {
    "io.elementary.wingpanel": "+    libgala-dev (>= 9.0.0),",
    "io.elementary.panel.power": "+Depends: gala (>= 9.0.0),",
    "io.elementary.session-settings": "+Depends: gnome-session-bin, gala (>= 9.0.0),",
}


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


def _recipe(package):
    return yaml.safe_load(
        (ROOT / "packages" / package / "package.yaml").read_text(encoding="utf-8")
    )


def test_gala_9_and_its_dbus_users_move_together():
    for package, (version, archive, packaging) in GALA_9_SET.items():
        recipe = _recipe(package)
        assert recipe["version"] == version
        assert recipe["source"]["url"].endswith(f"/archive/{archive}.tar.gz")
        # Other targets may add sources of their own, such as RPM-only patches.
        debian_tree = recipe["outputs"]["deb"]["upstream_packaging"]["debian_tree"]
        assert [
            source["url"].rsplit("/", 1)[1]
            for source in recipe["sources"]
            if source["filename"] == debian_tree
        ] == [f"{packaging}.tar.gz"]


def test_packages_that_need_gala_9_say_so():
    for package, floor in GALA_9_FLOORS.items():
        patches = _recipe(package)["outputs"]["deb"]["upstream_packaging"]["patches"]
        lines = [
            line
            for item in patches
            for line in (ROOT / item["path"]).read_text(encoding="utf-8").splitlines()
        ]
        assert any(line.startswith(floor) for line in lines), f"{package} accepts gala 8"
    # The RPM declares its own dependencies, without upstream's debian/ tree.
    target = "opensuse-tumbleweed"
    wingpanel = _recipe("io.elementary.wingpanel")["dependencies"]
    assert "pkgconfig(gala) >= 9.0.0" in wingpanel["build"]["targets"][target]
    for package in ("io.elementary.wingpanel", "io.elementary.session-settings"):
        runtime = _recipe(package).get("dependencies", {}).get("runtime", {})
        assert "gala >= 9.0.0" in runtime.get("targets", {}).get(target, []), package


def test_cells_that_need_gala_9_build_it_until_it_is_published():
    """The published index has gala 8 until this set is published as one wave."""
    needs_gala_9 = {
        "io.elementary.wingpanel",
        "io.elementary.panel.keyboard",
        "io.elementary.panel.power",
        "io.elementary.dock",
        "io.elementary.session-settings",
        # Their Tumbleweed RPMs require gala 9; the DEBs only call it over D-Bus.
        "io.elementary.portals",
        "io.elementary.settings-daemon",
    }
    for package in {*GALA_9_SET, *needs_gala_9}:
        peers = (_recipe(package).get("ci") or {}).get("peers", [])
        assert peers == (["gala"] if package in needs_gala_9 else []), package
