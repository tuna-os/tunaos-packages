"""Pantheon on Fedora 44 for bonito (#1262).

Fedora 44 has gala, wingpanel and some indicators, but not the session, the
greeter, Switchboard or the other indicators. This family builds those.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "src" / "pantheon"
MANIFEST = "build-order-pantheon-fedora.yml"
CELLS = {
    "pantheon-fedora-x86_64": ("x86_64", "fedora-44-ci-pantheon", "pantheon/44-x86_64"),
    "pantheon-fedora-aarch64": ("aarch64", "fedora-44-ci-pantheon-aarch64", "pantheon/44-aarch64"),
}
PLUGS = (
    "about applications bluetooth datetime display keyboard locale mouse-touchpad network "
    "notifications onlineaccounts pantheon-shell parental-controls power printers "
    "security-privacy sharing sound user-accounts wacom"
).split()
REQUESTED = {
    "switchboard",
    *(f"switchboard-plug-{plug}" for plug in PLUGS),
    *(
        f"wingpanel-indicator-{name}"
        for name in ("network", "nightlight", "notifications", "power", "sound")
    ),
    "pantheon-quick-settings",
    "lightdm-pantheon-greeter",
    "pantheon-initial-setup",
    "pantheon-agent-polkit",
    "pantheon-session",
    "pantheon-default-settings",
}
# Not requested, but the requested set does not install or start without them.
NEEDED = {"wingpanel", "pantheon-stylesheet", "pantheon-bluetooth-daemon"}


def load(name: str, script: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tiers() -> list[list[str]]:
    order = yaml.safe_load((ROOT / MANIFEST).read_text(encoding="utf-8"))
    return [[package["path"] for package in tier["packages"]] for tier in order["tiers"]]


def spec(name: str) -> str:
    return (SOURCES / name / f"{name}.spec").read_text(encoding="utf-8")


def requires(name: str) -> set[str]:
    return set(re.findall(r"^Requires: +(\S+)", spec(name), re.M))


def build_requires(name: str) -> set[str]:
    return set(re.findall(r"^BuildRequires: +(\S+)", spec(name), re.M))


def test_the_build_order_has_every_package_of_the_wave():
    paths = [path for tier in tiers() for path in tier]
    assert sorted(paths) == sorted(f"src/pantheon/{name}" for name in REQUESTED | NEEDED)
    assert {path.name for path in SOURCES.iterdir()} == REQUESTED | NEEDED


def test_the_libraries_build_before_the_plugins_that_link_them():
    assert set(tiers()[0]) == {"src/pantheon/switchboard", "src/pantheon/wingpanel"}


def test_the_factory_selects_both_fedora_cells():
    planner = load("package_factory_planner", "plan-package-factory.py")
    selected = {
        cell["id"]: cell for cell in planner.select_by(planner.all_cells(ROOT), "family=pantheon")
    }
    assert set(selected) == set(CELLS)
    for identity, (architecture, mock_config, _) in CELLS.items():
        cell = selected[identity]
        assert (cell["target"], cell["architecture"]) == ("fedora", architecture)
        assert (cell["manifest"], cell["mock_config"]) == (MANIFEST, mock_config)


def test_each_cell_can_publish_and_read_back_its_own_prefix():
    mirror = load("ghcr_repo_mirror", "ghcr_repo_mirror.py")
    registry = yaml.safe_load(
        (ROOT / "manifests" / "package-builds.yaml").read_text(encoding="utf-8")
    )
    declared = {cell["id"]: cell for cell in registry["native_builds"]}
    for identity, (architecture, mock_config, prefix) in CELLS.items():
        assert declared[identity]["r2_path"] == prefix
        assert mirror.route(prefix) == f"tuna-os/tunaos-repo/{prefix.replace('/', '-')}:current"
        config = (ROOT / "mock" / f"{mock_config}.cfg").read_text(encoding="utf-8")
        assert f"include('/etc/mock/fedora-44-{architecture}.cfg')" in config
        assert f"baseurl=https://repo.tunaos.org/{prefix}/" in config


def test_each_recipe_records_its_reference_packaging():
    for name in REQUESTED | NEEDED:
        text = spec(name)
        reference = re.search(
            r"^# Reference packaging: .+\n#   https://\S+\n#   commit [0-9a-f]{40,64}\n(# .*[Cc]hanges:)\n#   - ",
            text,
            re.M,
        )
        assert reference, f"{name} does not record its reference packaging and Fedora changes"
        assert re.search(r"^%global sha256 [0-9a-f]{64}$", text, re.M), name
        assert "sha256sum --check" in text, name


def test_wingpanel_replaces_the_fedora_build_that_cannot_be_installed():
    """Fedora 44's wingpanel requires libmutter-17, and Fedora 44 has mutter 50."""
    text = spec("wingpanel")
    assert "pkgconfig(libmutter-18)" in text
    # Above Fedora's own 1.fc44, below a later 2.fc44.
    assert re.search(r"^Release: +1%\{\?dist\}\.1$", text, re.M)


def test_the_greeter_is_one_that_lightdm_accepts():
    assert re.search(r"^Provides: +lightdm-greeter = 1\.2$", spec("lightdm-pantheon-greeter"), re.M)
    assert {"lightdm", "pantheon-session"} <= requires("lightdm-pantheon-greeter")


def test_plugins_require_the_owners_of_the_schemas_they_open():
    """GLib aborts the whole panel or settings window when a schema is missing."""
    for name, owner in {
        "switchboard-plug-bluetooth": "pantheon-bluetooth-daemon",
        "switchboard-plug-sharing": "pantheon-bluetooth-daemon",
        "switchboard-plug-keyboard": "wingpanel-indicator-sound",
        "switchboard-plug-power": "wingpanel-indicator-power",
        "switchboard-plug-notifications": "elementary-notifications",
        "switchboard-plug-pantheon-shell": "gala",
        "switchboard-plug-about": "elementary-settings-daemon",
        "pantheon-quick-settings": "elementary-settings-daemon",
        "wingpanel-indicator-notifications": "elementary-notifications",
        "pantheon-session": "gala-wayland",
    }.items():
        assert owner in requires(name), name


def test_recipes_declare_what_their_meson_files_look_up():
    """Mock installs only the declared BuildRequires. Upstream looks these up at configure time."""
    for name, needed in {
        # accountsservice/meson.build, for the directories of the interface files
        "pantheon-default-settings": {
            "pkgconfig(accountsservice)",
            "pkgconfig(dbus-1)",
            "pkgconfig(polkit-gobject-1)",
        },
        # data/meson.build: find_program('desktop-file-validate')
        "pantheon-initial-setup": {"desktop-file-utils"},
    }.items():
        assert needed <= build_requires(name), name
