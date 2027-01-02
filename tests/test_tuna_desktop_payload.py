"""The three tuna-desktop recipes ship the same payload for the packaged tag.

Follows upstream's packaging/arch/PKGBUILD at that tag, for the GTK shell
binaries and Runa (runa-tuna, tuna-settings) on the targets whose Rust meets
Runa's 1.99 floor, and the other beta.5 programs and data files on those targets,
Hummingbird and (without Runa) Wolfi.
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
    # The deb lists keep the GTK shell's 1.93 for ubuntu; `build.rust_version` is Runa's floor now.
    ubuntu_floor = re.search(r"rustc \(>= ([\d.]+)\)", " ".join(RECIPE["dependencies"]["build"]["targets"]["ubuntu"]))
    assert ubuntu_floor
    assert f"`rustc` of at least {ubuntu_floor.group(1)}" in " ".join(doc.split())
    assert f"below the {LAYER_SHELL_FLOOR} floor" in " ".join(doc.split())


# Runa needs Rust 1.99. The targets whose builder image installs that toolchain
# (measured, see docs/packaging/tuna-desktop-release.md) build it; the rest keep the GTK shell.
RUNA_TARGETS = ["arch", "fedora", "rawhide", "eln", "el10", "debian", "opensuse-tumbleweed", "gentoo"]
# The artifact contract reads RPM and DEB only, so the pacman and gpkg targets are not listed.
RUNA_RPM_DEB_TARGETS = [t for t in RUNA_TARGETS if t not in ("arch", "gentoo")]


def test_runa_is_a_scoped_offline_source_in_the_recipe_and_the_hummingbird_spec():
    runa = [s for s in RECIPE["sources"] if s.get("filename") == "tuna-desktop-runa-vendor.tar.gz"]
    assert len(runa) == 1 and runa[0]["targets"] == RUNA_TARGETS
    assert "tuna-desktop-runa-vendor-v1.0.0-beta.5" in runa[0]["url"]
    spec = SPEC.split("%changelog")[0]
    assert f"Source2:        {runa[0]['url'].replace('v1.0.0-beta.5', 'v%{upstream_version}')}" in spec
    assert "tar --extract --file %{SOURCE2}" in spec
    assert "(cd runa && cargo build --release --locked --offline --target-dir ../target/runa)" in spec
    # The offline build never runs upstream's fetching script (comments may name it).
    assert "runa/setup" not in "\n".join(line for line in spec.splitlines() if not line.startswith("#"))
    for binary in ("runa-tuna", "tuna-settings"):
        assert f"install -Dm0755 target/runa/release/{binary} %{{buildroot}}%{{_bindir}}/{binary}" in spec
        assert f"%{{_bindir}}/{binary}\n" in spec
    for need in ("vulkan-loader", "mesa-vulkan-drivers", "v4l-utils"):
        assert f"Requires:       {need}\n" in spec
    for tool in ("cargo", "rust"):
        assert f"BuildRequires:  {tool} >= 1.99\n" in spec
    sources = (ROOT / "src/hummingbird/tuna-desktop/sources").read_text()
    assert re.search(r"^SHA512 \(tuna-desktop-runa-vendor\.tar\.gz\) = [0-9a-f]{128}$", sources, re.M)


def test_runa_targets_raise_the_rust_floor_to_its_own_and_no_other_does():
    build = RECIPE["dependencies"]["build"]["targets"]
    for target, deps in build.items():
        names = " ".join(str(d) for d in deps)
        # Gentoo's floor is the ebuild's RUST_MIN_VER (build.rust_version), not an atom.
        assert ("1.99" in names) == (target in RUNA_TARGETS and target != "gentoo"), target
    assert RECIPE["build"]["rust_version"] == "1.99"


def test_runa_targets_check_runa_tuna_and_declare_it_in_the_artifact():
    assert set(RECIPE["files"]["targets"]) == set(RECIPE["verify"]["targets"]) == set(RUNA_TARGETS)
    for smoke in (t["smoke_append"] for t in RECIPE["verify"]["targets"].values()):
        assert 'test -x "/usr/bin/$b"' in smoke and "--version" in smoke
    artifact = {i["path"]: i for i in RECIPE["verify"]["artifact"]["files"]}
    for binary in ("runa-tuna", "tuna-settings"):
        assert artifact[f"/usr/bin/{binary}"]["mode"] == "0755"
        assert artifact[f"/usr/bin/{binary}"]["targets"] == RUNA_RPM_DEB_TARGETS


@pytest.mark.parametrize("target", RECIPE["targets"])
def test_the_release_doc_records_whether_each_target_builds_runa(target):
    table = [line for line in (ROOT / "docs/packaging/tuna-desktop-release.md").read_text().splitlines()
             if line.startswith(f"| `{target}`")]
    assert len(table) == 1, target
    assert ("| built" in table[0]) == (target in RUNA_TARGETS), table[0]
    # The measured compiler is in the row, not the recipe's 1.93 floor.
    assert re.search(r"\d\.\d{2,3}\.\d", table[0]), table[0]


# The PKGBUILD's other programs, data files and Settings' files (Runa's checkout).
BETA5_BINARIES = ["tuna-extensions", "tuna-identityd", "tuna-assisted", "tuna-assist-app", "tuna-clouddrive",
                  "tuna-portal-accounts", "tuna-mcp", "tuna-crash-agent", "tuna-read-aloud"]
BETA5_DATA = [
    "usr/libexec/tuna-dictation-engine",
    "usr/libexec/tuna-extensions",
    "usr/lib/systemd/user/tuna-identityd.service",
    "usr/share/dbus-1/services/org.tunaos.Identity1.service",
    "usr/share/applications/org.tunaos.AssistApp.desktop",
    "usr/share/glib-2.0/schemas/org.tuna.dictation.gschema.xml",
    "usr/share/ibus/component/tuna-dictation.xml",
    "usr/share/tuna/extensions",
    "usr/share/tuna-dictation",
]
SETTINGS_DATA = [
    "usr/share/applications/org.tunaos.Settings.desktop",
    "usr/share/polkit-1/actions/org.tunaos.settings.disk.policy",
    "etc/xdg/autostart/org.tunaos.Settings.Camera.desktop",
]


def test_the_other_beta5_programs_and_data_ship_on_the_runa_targets_only():
    for target in RUNA_TARGETS:
        files = RECIPE["files"]["targets"][target]
        for path in [f"usr/bin/{b}" for b in BETA5_BINARIES] + BETA5_DATA + SETTINGS_DATA:
            assert path in files, (target, path)
    assert "tuna-identityd" not in RECIPE["files"]["common"]


def test_the_dictation_model_is_pinned_and_scoped_like_runa():
    models = {s["filename"]: s for s in RECIPE["sources"] if s.get("filename", "").endswith(".gz")
              and "tinyasr" in s["url"]}
    assert set(models) == {"en-es-it-pt.tzf.gz", "silero_vad.onnx.gz"}
    for source in models.values():
        assert source["targets"] == RUNA_TARGETS and source["extract"] is False
        assert "c2e03f26442ab2e4b9e14c3919a85eede2f86d84" in source["url"]
        assert re.fullmatch(r"[0-9a-f]{64}", source["sha256"])
        assert source["destination"] == f"dictation-models/{source['filename']}"
    sources = (ROOT / "src/hummingbird/tuna-desktop/sources").read_text()
    for name in models:
        assert re.search(rf"^SHA512 \({re.escape(name)}\) = [0-9a-f]{{128}}$", sources, re.M)
        assert name in SPEC and name in WOLFI


@pytest.mark.parametrize("name", ["spec", "wolfi"])
def test_hummingbird_and_wolfi_build_every_beta5_program(name):
    text = TEXTS[name]
    for crate in ("tuna-extension-ports", "tuna-extensions-app", "tuna-identityd", "tuna-mcp", "tuna-dictation",
                  "tuna-crash-agent", "tuna-portal-accounts", "tuna-clouddrive", "tuna-assisted",
                  "tuna-assist-app", "tuna-read-aloud"):
        assert f"-p {crate}" in text, crate
    for binary in BETA5_BINARIES:
        assert binary in text, binary
    assert "tuna-dictation-engine" in text
    assert "glib-compile-schemas --strict" in text


def test_wolfi_build_environment_has_what_the_dictation_model_script_runs_on():
    # scripts/tuna-dictation-model is `#!/usr/bin/env bash` and calls `sha256sum --check --quiet`
    # and `mktemp`: BusyBox has no long options for the sum tools, and nothing else in the
    # environment is certain to bring bash.
    assert "scripts/tuna-dictation-model" in WOLFI
    packages = yaml.safe_load(WOLFI)["environment"]["contents"]["packages"]
    assert {"bash", "coreutils"} <= set(packages)


def test_wolfi_builds_runa_offline_with_rust_1_99():
    recipe = yaml.safe_load(WOLFI)
    packages = recipe["environment"]["contents"]["packages"]
    assert "rust-1.99" in packages and "rust-1.96" not in packages
    runtime = recipe["package"]["dependencies"]["runtime"]
    assert {"vulkan-loader", "mesa-vulkan-swrast"} <= set(runtime)
    assert "v4l-utils" not in runtime  # neither the Wolfi index nor wolfi/recipes has it
    assert not re.search(r"^\s*(\./)?(cd runa && )?\.?/?runa/setup\b", WOLFI, re.M)
    assert "CARGO_PROFILE_RELEASE_LTO=off" in WOLFI
    assert "(cd runa && cargo build --release --locked --offline --target-dir ../target/runa)" in WOLFI
    assert "expected-sha256: 35684babfb9ca95200db54924edb72811045dce34c110ec923fcc9b5b749ea1c" in WOLFI
    assert "target/runa/release/$bin" in WOLFI
    assert "runa-tuna tuna-settings" in WOLFI
    assert "runa/.deps/rune-adwaita/apps/tuna-settings/data" in WOLFI
    for data in SETTINGS_DATA:
        assert f"/{data}" in WOLFI and f"test -f /{data}" in WOLFI


def test_hummingbird_ships_settings_files_from_the_runa_checkout():
    for data in SETTINGS_DATA:
        assert data.split("/")[-1] in SPEC
    assert "runa/.deps/rune-adwaita/apps/tuna-settings/data/" in SPEC
