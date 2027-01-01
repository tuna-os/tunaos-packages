"""The three tuna-desktop recipes ship the same payload for the packaged tag.

Follows upstream's packaging/arch/PKGBUILD at that tag.
"""
from __future__ import annotations

import re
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


@pytest.mark.parametrize("name", ["spec", "wolfi"])
def test_every_recipe_has_the_payload_of_the_main_one(name):
    text = TEXTS[name]
    sources = {entry["source"] for entry in RECIPE["install"]["files"]}
    assert not {source for source in sources if source not in text and source not in ("LICENSE", "docs/nested-session.md")}
    for step in RECIPE["build"]["commands"]:
        if "runa/" in step and "sed" in step:
            # The same rewrite that lets Rust 1.96 build Runa.
            assert step.strip() in text
    built = re.search(r"cargo build --release --locked --offline (-p .*)", TEXTS["recipe"]).group(1)
    for crate in re.findall(r"-p (tuna-[a-z0-9-]+)", built):
        assert f"-p {crate}" in text
    for program in re.findall(r"target/(?:runa/)?release/([a-z-]+) ", " ".join(RECIPE["install"]["commands"])):
        assert program.removeprefix("tuna-") in text


@pytest.mark.parametrize("name", TEXTS)
def test_every_recipe_ships_runa_and_its_settings_app(name):
    for program in ("runa-tuna", "tuna-settings"):
        assert f"install -Dm0755 target/runa/release/{program}" in TEXTS[name]
    assert "tuna-desktop-runa-vendor.tar.gz" in TEXTS[name]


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


def test_the_wolfi_test_greps_for_text_the_geoclue_patch_adds():
    patch = (ROOT / "wolfi/recipes/tuna-desktop/geoclue-agent-policy-apk.patch").read_text()
    added = [line[1:] for line in patch.splitlines()
             if line.startswith("+") and not line.startswith("+++")]
    wanted = re.findall(r'grep -q "([^"]+)" /usr/libexec/tuna-geoclue-agent-policy', WOLFI)
    assert wanted
    for text in wanted:
        assert any(text in line for line in added), text


# The locked gtk4-session-lock-sys 0.5.0 is built with v1_2, and its system-deps
# metadata then requires gtk4-layer-shell-0 >= 1.2.
LAYER_SHELL_FLOOR = "1.2"


@pytest.mark.parametrize("path", [
    "packages/tuna-desktop/package.yaml",
    "src/hummingbird/tuna-desktop/tuna-desktop.spec",
    "scripts/stage-tuna-desktop-el10.py",
])
def test_every_layer_shell_floor_matches_the_locked_crates(path):
    text = (ROOT / path).read_text().split("%changelog")[0]
    floors = re.findall(
        r"(?:gtk4-layer-shell(?:-0\)|0|-dev)? \(?>= |>=gui-libs/gtk4-layer-shell-)(\d+\.\d+)",
        text)
    assert floors
    assert set(floors) == {LAYER_SHELL_FLOOR}


def test_the_release_doc_states_the_current_floors():
    doc = (ROOT / "docs/packaging/tuna-desktop-release.md").read_text()
    assert f"`rustc` of at least {RECIPE['build']['rust_version']}" in " ".join(doc.split())
    assert f"below the {LAYER_SHELL_FLOOR} floor" in " ".join(doc.split())
