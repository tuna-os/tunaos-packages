"""The three tuna-desktop recipes ship the same payload for the packaged tag.

Follows upstream's packaging/arch/PKGBUILD at that tag, for the GTK shell
binaries (Runa and the other beta.5 services are not packaged yet).
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RECIPE = yaml.safe_load((ROOT / "packages/tuna-desktop/package.yaml").read_text())
SPEC = (ROOT / "src/hummingbird/tuna-desktop/tuna-desktop.spec").read_text()
WOLFI = (ROOT / "wolfi/recipes/tuna-desktop.yaml").read_text()
TEXTS = {"recipe": yaml.safe_dump(RECIPE, width=10000), "spec": SPEC.split("%changelog")[0], "wolfi": WOLFI}


@pytest.mark.parametrize("source", [
    "share/pam.d/tuna-lock-smartcard",
    "share/dbus-1/services/org.kde.StatusNotifierWatcher.service",
    "share/xdg-desktop-portal/portals/tuna-session.portal",
    "share/gnome-control-center/keybindings/50-tuna-shell.xml",
])
@pytest.mark.parametrize("name", TEXTS)
def test_every_recipe_installs_the_data_file(name, source):
    assert source in TEXTS[name]


@pytest.mark.parametrize("name", TEXTS)
def test_the_removed_shell_host_binary_is_not_packaged(name):
    # Since v1.0.0-beta.5 crates/shell-host builds only tuna-ibus-bridge.
    assert "bin/tuna-shell-host" not in TEXTS[name]
    assert "session shell-host" not in TEXTS[name]
    assert "tuna-session tuna-shell-host" not in TEXTS[name]


def test_the_smartcard_pam_service_is_a_config_file():
    assert "etc/pam.d/tuna-lock-smartcard" in RECIPE["outputs"]["arch"]["backup"]
    assert "%config(noreplace) %{_sysconfdir}/pam.d/tuna-lock-smartcard" in SPEC


def test_extensions_and_recording_have_their_programs():
    for target, depends in RECIPE["dependencies"]["runtime"]["targets"].items():
        assert any(d.endswith("xdg-dbus-proxy") for d in depends), target
        if target != "gentoo":
            assert any("pipewire" in d and ("gst" in d or "gstreamer" in d) for d in depends), target
    assert "Requires:       xdg-dbus-proxy" in SPEC
    assert "- xdg-dbus-proxy" in WOLFI
