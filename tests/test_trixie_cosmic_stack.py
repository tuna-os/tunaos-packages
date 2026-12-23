"""Validate the Debian 13 (trixie) COSMIC recipes, capabilities, and queue."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402

WAVE_ONE = (
    "pop-icon-theme",
    "pop-launcher",
    "cosmic-bg",
    "cosmic-idle",
    "cosmic-notifications",
    "cosmic-osd",
    "cosmic-panel",
    "cosmic-randr",
    "cosmic-settings-daemon",
    "cosmic-settings",
    "cosmic-greeter",
    "xdg-desktop-portal-cosmic",
    "cosmic-app-library",
    "cosmic-applets",
    "cosmic-files",
    "cosmic-screenshot",
    "cosmic-term",
    "cosmic-wallpapers",
    "cosmic-workspaces",
    "cosmic-initial-setup",
    "cosmic-osk",
)

ALL_COSMIC_ROOTS = {
    *WAVE_ONE,
    "cosmic-icon-theme",
    "cosmic-comp",
    "cosmic-launcher",
    "cosmic-session",
}

REQUIRED_TRIXIE_CAPABILITIES = {
    "rust": ["rustc-web", "cargo-web"],
    "c-compiler": ["build-essential"],
    "cpp-compiler": ["g++"],
    "pkg-config": ["pkg-config"],
    "cmake": ["cmake"],
    "ninja": ["ninja-build"],
    "wayland-dev": ["libwayland-dev"],
    "libxkbcommon-dev": ["libxkbcommon-dev"],
    "libinput-dev": ["libinput-dev"],
    "pipewire-dev": ["libpipewire-0.3-dev"],
    "gbm-dev": ["libgbm-dev"],
    "pixman-dev": ["libpixman-1-dev"],
    "dav1d-dev": ["libdav1d-dev"],
    "libdisplay-info-dev": ["libdisplay-info-dev"],
    "gettext": ["gettext"],
    "dbus": ["dbus"],
    "dbus-dev": ["libdbus-1-dev"],
    "bluez": ["bluez"],
    "bluez-dev": ["libbluetooth-dev"],
    "lmdb-dev": ["liblmdb-dev"],
    "lmdb": ["liblmdb0"],
    "pam-dev": ["libpam0g-dev"],
    "flatpak": ["flatpak"],
}


def _load_recipe(name: str) -> dict:
    return tideforge.load_yaml(ROOT / "packages" / name / "package.yaml")


def test_trixie_desktop_capabilities_resolve_to_trixie_names() -> None:
    """Every desktop build capability maps cleanly on trixie with rustc-web/cargo-web."""
    catalog = tideforge.load_dependency_catalog()
    for capability, expected in REQUIRED_TRIXIE_CAPABILITIES.items():
        assert catalog[capability]["trixie"] == expected


def test_cosmic_queue_declares_trixie_with_all_roots() -> None:
    """The COSMIC trixie queue covers Waves 1-4."""
    queues = yaml.safe_load((ROOT / "manifests" / "target-queues" / "cosmic.yaml").read_text())["queues"]
    trixie = queues["trixie"]
    assert trixie["format"] == "deb"
    assert trixie["implementation"] == "tideforge-debian"
    assert trixie["suite"] == "trixie"
    assert set(trixie["roots"]) == ALL_COSMIC_ROOTS
    assert len(trixie["roots"]) == 25
    assert {"container-build", "apt-stage-install", "greetd-login", "cosmic-session-smoke"} <= set(
        trixie["gates"]
    )


def test_wave_one_recipes_validate_render_and_avoid_bare_cargo_on_trixie() -> None:
    """Wave-1 COSMIC recipes validate, render trixie metadata, and have no cross-cell deps."""
    for name in WAVE_ONE:
        recipe = _load_recipe(name)
        assert "trixie" in recipe["targets"], name
        tideforge.validate(recipe, "trixie")
        rendered = tideforge.render_deb(recipe, "trixie")
        assert f"({recipe['version']}-{recipe.get('release', 1)}) trixie;" in rendered["debian/changelog"]
        build_deps = tideforge.target_dependencies(recipe, "trixie")
        runtime_deps = tideforge.target_runtime_dependencies(recipe, "trixie")
        assert "cargo" not in build_deps, name
        assert "rustc" not in build_deps, name
        capabilities = (recipe.get("dependencies") or {}).get("build", {}).get("capabilities", [])
        if "rust" in capabilities:
            assert "rustc-web" in build_deps, name
            assert "cargo-web" in build_deps, name
        cross_cell = {dep.split()[0] for dep in build_deps + runtime_deps} & ALL_COSMIC_ROOTS
        assert not cross_cell, f"{name} must not depend on unpublished COSMIC cells: {sorted(cross_cell)}"


def test_trixie_session_pulls_in_the_dlopened_wayland_egl() -> None:
    """The COSMIC clients dlopen libwayland-egl.so.1, so dh_shlibdeps misses it.

    Without it cosmic-panel, cosmic-app-library and cosmic-files-applet panic in
    wgpu ("incompatible window kind") and the session restarts them forever.
    """
    rendered = tideforge.render_deb(_load_recipe("cosmic-session"), "trixie")
    depends = next(
        line for line in rendered["debian/control"].splitlines() if line.startswith("Depends:")
    )
    assert "libwayland-egl1" in depends.replace(",", " ").split()


def test_deb_publish_planner_plans_trixie_cosmic_wave_one_for_both_arches() -> None:
    """plan-deb-publish.py plans all 21 Wave-1 recipes on debian-trixie for amd64 and arm64."""
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "plan-deb-publish.py"),
            "--packages",
            ",".join(WAVE_ONE),
            "--distros",
            "debian-trixie",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    plan = json.loads(result.stdout)
    assert plan["distros"] == ["debian-trixie"]
    assert plan["arches"] == ["amd64", "arm64"]
    assert plan["count"] == len(WAVE_ONE) * 2
    assert plan["verify_count"] == 2


def test_probe_target_dependencies_supports_trixie_dry_run() -> None:
    """probe-target-dependencies.py resolves trixie capabilities and debian:trixie image."""
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "probe-target-dependencies.py"),
            str(ROOT / "packages" / "cosmic-panel" / "package.yaml"),
            "--target",
            "trixie",
            "--dry-run",
            "--json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(result.stdout)["trixie"]
    assert report["status"] == "not-run"
    assert report["image"] == "docker.io/library/debian:trixie"
    assert {"rustc-web", "cargo-web", "pkg-config", "libwayland-dev", "libxkbcommon-dev"} <= set(
        report["dependencies"]
    )


def test_trixie_published_index_is_declared_for_both_arches() -> None:
    """The published flat trixie repo is available to both build architectures."""
    manifest = yaml.safe_load((ROOT / "manifests" / "package-factory.yaml").read_text())
    target = manifest["targets"]["trixie"]
    expected = "https://repo.tunaos.org/tideforge/debian-trixie/"
    assert target["published_index"] == {"amd64": expected, "arm64": expected}
    assert "published_index_pending" not in target
    for arch in ("amd64", "arm64"):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "published_index.py"), "trixie", arch, "--join"],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0 and result.stdout.strip() == expected


def test_wave_one_trixie_build_fixes():
    """Run 50601200090 failures: missing -dev packages and old trixie just."""
    root = Path(__file__).resolve().parent.parent / "packages"

    def recipe(name):
        return yaml.safe_load((root / name / "package.yaml").read_text())

    greeter = recipe("cosmic-greeter")["dependencies"]["build"]["targets"]
    for target in ("debian", "trixie", "ubuntu"):
        assert "libdav1d-dev" in greeter[target]
        assert "libclang-dev" in greeter[target]
    applets = recipe("cosmic-applets")["dependencies"]["build"]["targets"]
    for target in ("debian", "trixie", "ubuntu"):
        assert "libxkbcommon-dev" in applets[target]
    install = recipe("cosmic-app-library")["install"]["commands"]
    # No `just` (trixie's is too old to parse the justfile's cargo:: modules).
    assert not any(c.split()[0] == "just" for c in install)
    joined = "\n".join(install)
    for dst in ("usr/bin/cosmic-app-library",
                "usr/share/applications/com.system76.CosmicAppLibrary.desktop",
                "usr/share/metainfo/com.system76.CosmicAppLibrary.metainfo.xml",
                "usr/share/icons/hicolor/scalable/apps/com.system76.CosmicAppLibrary.svg"):
        assert "{destdir}/" + dst in joined


def test_waves_two_to_four_are_scheduled_on_trixie():
    """Waves 2-4 are queued, target-valid, and resolve Rust through trixie's catalog."""
    queue = yaml.safe_load((ROOT / "manifests" / "target-queues" / "cosmic.yaml").read_text())["queues"]["trixie"]
    for name in ("cosmic-icon-theme", "cosmic-comp", "cosmic-launcher", "cosmic-session"):
        recipe = _load_recipe(name)
        assert "trixie" in recipe["targets"], name
        assert name in queue["roots"], name
        tideforge.validate(recipe, "trixie")
        rendered = tideforge.render_deb(recipe, "trixie")
        assert f"({recipe['version']}-{recipe.get('release', 1)}) trixie;" in rendered["debian/changelog"]
        build = tideforge.target_dependencies(recipe, "trixie")
        assert "cargo" not in build, name
        capabilities = (recipe.get("dependencies") or {}).get("build", {}).get("capabilities", [])
        if "rust" in capabilities:
            assert "rustc-web" in build, name
            assert "cargo-web" in build, name
    comp = _load_recipe("cosmic-comp")["dependencies"]["build"]["targets"]["trixie"]
    assert "libseat-dev" in comp


def test_trixie_launcher_install_avoids_unsupported_just_modules():
    """Debian trixie's just cannot parse the launcher's cargo:: module recipes."""
    recipe = _load_recipe("cosmic-launcher")
    assert recipe["install"]["commands"][0] == "just rootdir={destdir} prefix=/usr install"
    compatibility = recipe["build"]["targets"]["trixie"]["commands"][0]
    assert "cat > justfile <<'EOF'" in compatibility
    justfile = compatibility.split("<<'EOF'\n", 1)[1].split("\nEOF", 1)[0]
    assert "cargo::" not in justfile
    for path in (
        "bin-dst := base-dir / 'bin' / name",
        "desktop-dst := share-dir / 'applications' / (appid + '.desktop')",
        "appdata-dst := share-dir / 'appdata' / (appid + '.metainfo.xml')",
        "icon-dst := icon-size-dir / (appid + '.svg')",
    ):
        assert path in justfile


def test_deb_recipes_with_xkbcommon_headers_also_get_pkg_config():
    """Run 50907223407: cosmic-launcher had the headers but no pkg-config binary.

    smithay-client-toolkit's build.rs probes xkbcommon through pkg-config, and
    neither libxkbcommon-dev nor the minimal deb buildroot pulls it in.
    """
    for name in sorted(ALL_COSMIC_ROOTS):
        recipe = _load_recipe(name)
        for target in sorted({"debian", "trixie", "ubuntu"} & set(recipe["targets"])):
            build = tideforge.target_dependencies(recipe, target)
            if "libxkbcommon-dev" in build:
                assert "pkg-config" in build, f"{name} on {target}"
