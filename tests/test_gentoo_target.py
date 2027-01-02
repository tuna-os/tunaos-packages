"""The gentoo target renders tuna-desktop into a Portage overlay (ADR 0002, #838).

The ebuild is generated from the recipe, so these pin the parts a Gentoo
consumer depends on: the PMS version and path guppy installs
(gui-wm/tuna-desktop-1.0.0_beta5), the pinned sources under collision-free
DISTDIR names, cargo.eclass with the recipe's Rust floor, the recipe's own
commands, and the gpkg wiring through the cell, cache and publisher.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("tideforge", ROOT / "scripts" / "tideforge.py")
tideforge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tideforge)

# Pinned to release 1 so the expected ebuild names do not move with every recipe release bump.
TUNA = {**yaml.safe_load((ROOT / "packages" / "tuna-desktop" / "package.yaml").read_text(encoding="utf-8")), "release": 1}
EBUILD_PATH = "gui-wm/tuna-desktop/tuna-desktop-1.0.0_beta5.ebuild"


@pytest.mark.parametrize(
    ("version", "expected"),
    [("1.0.0~beta.3", "1.0.0_beta3"), ("1.2.3", "1.2.3"), ("2.0~rc2", "2.0_rc2"), ("1.0~alpha", "1.0_alpha")],
)
def test_recipe_versions_take_their_pms_spelling(version, expected):
    assert tideforge.gentoo_version(version) == expected


@pytest.mark.parametrize("version", ["1.0.0~dev.1", "1.0.0+git5", "1.0a"])
def test_versions_without_a_pms_spelling_fail(version):
    with pytest.raises(SystemExit):
        tideforge.gentoo_version(version)


def test_release_above_one_is_a_gentoo_revision():
    recipe = dict(TUNA, release=3)
    assert tideforge.gentoo_pf(recipe) == "tuna-desktop-1.0.0_beta5-r2"


def test_tuna_desktop_renders_a_one_package_overlay():
    rendered = tideforge.render(TUNA, "gentoo")
    assert set(rendered) == {
        "profiles/repo_name", "profiles/categories", "metadata/layout.conf", EBUILD_PATH,
    }
    assert rendered["profiles/repo_name"] == "tunaos\n"
    assert "masters = gentoo" in rendered["metadata/layout.conf"]


def test_every_overlay_declares_the_categories_gentoo_does_not_have():
    """`ebuild manifest` dies with a KeyError on a category no repo lists.

    Recipes render into one shared overlay (a wave, the published zip) and each
    writes this file, so its content must not depend on the recipe.
    """
    in_gentoo = {"gui-wm"}
    used, contents = set(), set()
    for path in sorted((ROOT / "packages").glob("*/package.yaml")):
        recipe = yaml.safe_load(path.read_text(encoding="utf-8"))
        if "gentoo" in (recipe.get("targets") or []):
            used.add(recipe["outputs"]["gpkg"]["category"])
            contents.add(tideforge.render(recipe, "gentoo")["profiles/categories"])
    assert len(contents) == 1
    assert set(contents.pop().split()) == used - in_gentoo


def test_the_ebuild_uses_cargo_eclass_at_the_recipe_floor():
    ebuild = tideforge.render(TUNA, "gentoo")[EBUILD_PATH]
    # Runa's rust-version; stable amd64 has rust-bin 1.99.1.
    assert ebuild.index('RUST_MIN_VER="1.99"') < ebuild.index("inherit cargo")
    assert "${RUST_DEPEND}" in ebuild.split('BDEPEND="', 1)[1]
    assert 'LICENSE="GPL-3+"' in ebuild
    assert 'KEYWORDS="amd64"' in ebuild
    assert "cargo_gen_config" in ebuild
    assert "cargo_env bash -euo pipefail <<'TIDEFORGE_EOF'" in ebuild
    assert ">=gui-libs/gtk4-layer-shell-1.2" in ebuild


def test_the_gentoo_ebuild_builds_installs_and_smoke_checks_runa_offline():
    ebuild = tideforge.render(TUNA, "gentoo")[EBUILD_PATH]
    compile_phase = ebuild.split("src_compile() {", 1)[1].split("\n}\n", 1)[0]
    install_phase = ebuild.split("src_install() {", 1)[1].split("\n}\n", 1)[0]
    # The Runa vendor tree and the dictation models are unpacked; runa/setup never runs.
    assert "tuna-desktop-runa-vendor.tar.gz" in ebuild
    assert "dictation-models/en-es-it-pt.tzf.gz" in ebuild and "dictation-models/silero_vad.onnx.gz" in ebuild
    assert "runa/setup" not in ebuild
    assert "(cd runa && cargo build --release --locked --offline --target-dir ../target/runa)" in compile_phase
    assert "-p tuna-read-aloud" in compile_phase
    for binary in ("runa-tuna", "tuna-settings"):
        assert f"install -Dm0755 target/runa/release/{binary} ${{D}}/usr/bin/{binary}" in install_phase
    assert "scripts/tuna-dictation-model" in install_phase
    # gstreamer-rs builds against GStreamer; Runa draws with Vulkan; Settings' Webcam panel runs v4l2-ctl.
    bdepend = ebuild.split('BDEPEND="', 1)[1].split('"\n', 1)[0]
    rdepend = ebuild.split('RDEPEND="', 1)[1].split('"\n', 1)[0]
    for atom in ("media-libs/gstreamer", "media-libs/gst-plugins-base"):
        assert atom in bdepend.split()
    # tuna-assisted and tuna-assist-app link GStreamer at run time, and the clean-install smoke
    # runs them with only RDEPEND installed; attended help's pipeline needs gst-plugins-good.
    for atom in ("media-libs/gstreamer", "media-libs/gst-plugins-base", "media-libs/gst-plugins-good"):
        assert atom in rdepend.split()
    assert 'DEPEND="${RDEPEND}"' in ebuild
    for atom in ("media-libs/vulkan-loader", "media-libs/libv4l"):
        assert atom in rdepend.split()
    assert "media-tv/v4l-utils" not in ebuild
    # A USE-conditional atom makes emerge stop on the builder's profile, which has no vulkan flag.
    assert "media-libs/mesa[vulkan]" not in ebuild
    files = TUNA["files"]["targets"]["gentoo"]
    assert "usr/bin/runa-tuna" in files and "usr/bin/tuna-settings" in files
    smoke = tideforge.verify_metadata(TUNA, "gentoo")["smoke"]
    assert "for b in runa-tuna tuna-settings " in smoke
    assert 'test -x "/usr/bin/$b"' in smoke and '$b --version' in smoke
    # Every other target's smoke is unchanged: it does not check Runa without building it.
    assert "runa-tuna" not in tideforge.verify_metadata(TUNA, "noble")["smoke"]


def test_sources_are_the_pinned_archives_under_versioned_distfile_names():
    ebuild = tideforge.render(TUNA, "gentoo")[EBUILD_PATH]
    assert (
        "tuna-desktop-vendor.tar.gz -> tuna-desktop-1.0.0_beta5-tuna-desktop-vendor.tar.gz" in ebuild
    )
    assert "v1.0.0-beta.5.tar.gz -> tuna-desktop-1.0.0_beta5-v1.0.0-beta.5.tar.gz" in ebuild
    # trixie's private gtk4-layer-shell never reaches Gentoo, which has 1.3.0.
    assert "gtk4-layer-shell-1.3.0.tar.gz" not in ebuild
    assert 'S="${WORKDIR}/tuna-desktop-1.0.0-beta.5"' in ebuild


def test_the_recipe_commands_run_unchanged_with_destdir_as_D():
    ebuild = tideforge.render(TUNA, "gentoo")[EBUILD_PATH]
    compile_phase = ebuild.split("src_compile() {", 1)[1].split("\n}\n", 1)[0]
    install_phase = ebuild.split("src_install() {", 1)[1].split("\n}\n", 1)[0]
    assert "export TUNA_VERSION=v1.0.0-beta.5" in compile_phase
    assert "cargo build --release --locked --offline" in compile_phase
    assert "cp -a share/tuna-desktop/icons/. ${D}/usr/share/tuna-desktop/icons/" in install_phase
    assert "{destdir}" not in install_phase
    # files.common is exact on every format; Portage would compress the doc.
    assert "docompress -x /usr/share/doc/tuna-desktop/nested-session.md" in install_phase
    assert "meson setup" not in ebuild and "patchelf" not in ebuild


def test_a_gpkg_target_requires_a_category():
    recipe = copy.deepcopy(TUNA)
    del recipe["outputs"]["gpkg"]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_only_custom_recipes_render_ebuilds():
    recipe = dict(copy.deepcopy(TUNA), build_system="cargo")
    with pytest.raises(SystemExit):
        tideforge.render_ebuild(recipe, "gentoo")


def test_the_cell_and_publisher_carry_gpkg_artifacts():
    for path in (
        ".github/workflows/package-factory-cell.yml",
        ".github/actions/tideforge-cached-cell/action.yml",
    ):
        assert "-name '*.gpkg.tar'" in (ROOT / path).read_text(encoding="utf-8"), path
    runner = (ROOT / "scripts" / "run-package-factory-cell.sh").read_text(encoding="utf-8")
    verify = (ROOT / "scripts" / "verify-package-factory-cell.sh").read_text(encoding="utf-8")
    assert "\n  gpkg)\n" in runner and "gentoo-build-cell.sh" in runner
    assert "\n  gpkg)\n" in verify and "gentoo-clean-install.sh" in verify


def test_the_publish_plan_targets_the_contract_paths():
    plan = subprocess.run(
        [sys.executable, "scripts/plan-gentoo-publish.py", "--packages", "tuna-desktop"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    result = json.loads(plan.stdout)
    assert result["publish"]["include"] == [{
        "arch": "amd64",
        "src": "gentoo/binpkgs/amd64",
        "served": "https://repo.tunaos.org/gentoo/binpkgs/amd64/",
        "runner": "ubuntu-latest",
    }]
    (build,) = result["build"]["include"]
    assert build["atom"] == "gui-wm/tuna-desktop"
    assert build["cell_id"] == "tideforge-tuna-desktop-gentoo-amd64"
    assert "tuna-desktop" in result["overlay_packages"]
    assert result["overlay_url"] == "https://repo.tunaos.org/gentoo/overlay/tunaos-overlay.zip"


def test_overlay_sync_identifies_the_verifier_without_changing_emaint_args(tmp_path, monkeypatch):
    import os

    emaint = tmp_path / "emaint"
    emaint.write_text(
        "import json, sys, urllib.request\n"
        "print(json.dumps([sys.argv[1:], urllib.request._opener.addheaders]))\n",
        encoding="utf-8",
    )
    emaint.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    script = (ROOT / "scripts/gentoo-clean-install.sh").read_text(encoding="utf-8")
    wrapper = script.split("  python3 - <<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    result = subprocess.run(
        [sys.executable, "-c", wrapper], check=True, capture_output=True, text=True,
    )
    args, headers = json.loads(result.stdout)
    assert args == ["sync", "--repo", "tunaos"]
    assert headers == [["User-Agent", "TunaOS-Package-Verifier/1.0"]]


binhost = importlib.util.module_from_spec(
    spec := importlib.util.spec_from_file_location("gentoo_binhost", ROOT / "scripts" / "gentoo_binhost.py"))
spec.loader.exec_module(binhost)

# The shape emaint writes: a header stanza, then one stanza per gpkg.
PACKAGES = """\
ARCH: amd64
PACKAGES: 2
VERSION: 0

BUILD_ID: 1
CPV: gui-wm/tuna-desktop-1.0.0_beta5
PATH: gui-wm/tuna-desktop/tuna-desktop-1.0.0_beta5-1.gpkg.tar
RDEPEND: sys-apps/dbus dev-libs/glib:2 >=gui-libs/gtk-4.12:4[wayland] >=gui-libs/gtk4-layer-shell-1.1 || ( a/b c/d ) !x/blocked

BUILD_ID: 1
CPV: gui-wm/tuna-desktop-0.9.0
PATH: gui-wm/tuna-desktop/tuna-desktop-0.9.0-1.gpkg.tar
"""


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("1.0.0_beta3", "1.0.0", -1),
        ("1.0.0_rc1", "1.0.0_beta3", 1),
        ("1.0", "1.0_p1", -1),
        ("1.01", "1.1", -1),
        ("1.0-r1", "1.0", 1),
        ("1.0a", "1.0", 1),
        ("1.2.3", "1.2.3", 0),
    ],
)
def test_pms_version_ordering(left, right, expected):
    assert binhost.compare(left, right) == expected


def test_a_binhost_index_reads_into_the_standard_shape():
    index = binhost.parse_packages(PACKAGES)
    package = index["packages"]["gui-wm/tuna-desktop"]
    assert package["evr"] == "1.0.0_beta5"
    assert package["arch"] == "amd64"
    assert "gui-libs/gtk" in package["requires"]
    assert ("gui-libs/gtk4-layer-shell", ">=", "1.1") in package["requires_versioned"]
    # Alternatives and blockers are never hard requirements.
    assert not {"a/b", "c/d", "x/blocked"} & set(package["requires"])
    rows = list(binhost.iter_rows(PACKAGES))
    assert [row["evr"] for row in rows] == ["1.0.0_beta5", "0.9.0"]
    assert rows[0]["location"] == "gui-wm/tuna-desktop/tuna-desktop-1.0.0_beta5-1.gpkg.tar"


def test_satisfies_speaks_pms_operators():
    assert binhost.satisfies("1.3.0", ">=", "1.1")
    assert not binhost.satisfies("1.0.4", ">=", "1.1")
    assert binhost.satisfies("1.2.3-r2", "~", "1.2.3")
    assert binhost.satisfies("5.8.1", "=*", "5.8")
    assert not binhost.satisfies("5.80", "=*", "5.8")


@pytest.mark.parametrize(
    ("spdx", "expected"),
    [
        ("CC-BY-SA-4.0", "CC-BY-SA-4.0"),
        ("MPL-2.0", "MPL-2.0"),
        ("Apache-2.0 AND GPL-3.0-only AND MIT", "Apache-2.0 GPL-3 MIT"),
        ("MIT OR Apache-2.0", "|| ( MIT Apache-2.0 )"),
        ("Unknown-1.0", ""),
        ("MIT AND Unknown-1.0", ""),
    ],
)
def test_spdx_expressions_map_to_gentoo_licenses(spdx, expected):
    assert tideforge.gentoo_license(spdx) == expected


def test_gpkg_name_overrides_the_ebuild_atom():
    recipe = dict(TUNA, outputs={"gpkg": {"category": "cosmic-base", "name": "cosmic-icons"}})
    assert tideforge.gentoo_atom(recipe) == "cosmic-base/cosmic-icons"
    assert tideforge.gentoo_pf(recipe) == "cosmic-icons-1.0.0_beta5"
    assert tideforge.gentoo_atom(TUNA) == "gui-wm/tuna-desktop"
    files = tideforge.render_ebuild(recipe, "gentoo")
    assert "cosmic-base/cosmic-icons/cosmic-icons-1.0.0_beta5.ebuild" in files


def test_a_meson_recipe_renders_an_eclass_ebuild():
    recipe = copy.deepcopy(TUNA)
    for key in ("sources", "build", "install", "outputs"):
        recipe.pop(key, None)
    recipe.update(
        name="pop-icon-theme",
        version="3.5.0",
        license="CC-BY-SA-4.0",
        build_system="meson",
        source={"url": "https://github.com/pop-os/icon-theme/archive/v3.5.0.tar.gz",
                "sha256": "0" * 64, "directory": "icon-theme-3.5.0"},
        dependencies={},
        outputs={"gpkg": {"category": "cosmic-base"}},
    )
    ebuild = tideforge.render_ebuild(recipe, "gentoo")["cosmic-base/pop-icon-theme/pop-icon-theme-3.5.0.ebuild"]
    assert "inherit meson" in ebuild
    assert "meson_src_configure" in ebuild and "meson_src_install" in ebuild
    assert 'LICENSE="CC-BY-SA-4.0"' in ebuild
    assert "TIDEFORGE_EOF" not in ebuild


def _meson_recipe():
    recipe = copy.deepcopy(TUNA)
    for key in ("sources", "build", "install", "outputs"):
        recipe.pop(key, None)
    recipe.update(
        name="pop-icon-theme",
        version="3.5.0",
        license="CC-BY-SA-4.0",
        build_system="meson",
        source={"url": "https://github.com/pop-os/icon-theme/archive/v3.5.0.tar.gz",
                "sha256": "0" * 64, "directory": "icon-theme-3.5.0"},
        dependencies={},
        outputs={"gpkg": {"category": "cosmic-base"}},
    )
    return recipe


def test_meson_options_are_quoted_into_emesonargs():
    recipe = _meson_recipe()
    recipe["build"] = {"meson_options": ["-Dfoo=a b", "-Dbar=enabled"]}
    ebuild = tideforge.render_ebuild(recipe, "gentoo")["cosmic-base/pop-icon-theme/pop-icon-theme-3.5.0.ebuild"]
    assert "local emesonargs=(" in ebuild
    assert "'-Dfoo=a b'" in ebuild
    assert "-Dbar=enabled" in ebuild


def test_meson_ebuild_rejects_content_it_would_drop():
    recipe = _meson_recipe()
    recipe["build"] = {"prepare": ["echo hi"]}
    with pytest.raises(SystemExit):
        tideforge.render_ebuild(recipe, "gentoo")


def test_cosmic_icon_wave_renders_with_in_wave_dependency():
    """The first COSMIC wave members (#1253): meson pop-icon-theme and the
    cosmic-icons atom, whose runtime dependency is the other wave member.
    cosmic-icon-theme heads the wave that builds pop-icon-theme alongside it,
    so the single cell can resolve its dependency."""
    def load(name):
        return yaml.safe_load((ROOT / "packages" / name / "package.yaml").read_text(encoding="utf-8"))
    pop_recipe = load("pop-icon-theme")
    tideforge.validate(pop_recipe, "gentoo")
    pop = tideforge.render(pop_recipe, "gentoo")
    assert "inherit meson" in pop["cosmic-base/pop-icon-theme/pop-icon-theme-3.5.0.ebuild"]
    icons = load("cosmic-icon-theme")
    assert "gentoo" in icons["targets"]
    assert tideforge.gentoo_wave(icons) == ["pop-icon-theme"]
    tideforge.validate(icons, "gentoo")
    files = tideforge.render(icons, "gentoo")
    ebuild = files["cosmic-base/cosmic-icons/cosmic-icons-1.10.0.ebuild"]
    assert "cosmic-base/pop-icon-theme" in ebuild


def test_cosmic_wallpapers_renders_as_a_gentoo_leaf():
    # #1253: data-only leaf of the COSMIC stack, built from the upstream tarball.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-wallpapers/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-wallpapers/cosmic-wallpapers-1.9.0.ebuild"]
    assert "dev-build/make" in ebuild
    assert "sys-devel/make" not in ebuild
    assert "pop-os/cosmic-wallpapers" in ebuild


def _stage_cell(tmp_path, package, gpkgs):
    """Run the publisher's staging script over dummy gpkgs, as a cell leaves them."""
    artifacts, stage = tmp_path / "artifacts", tmp_path / "stage"
    artifacts.mkdir()
    for gpkg in gpkgs:
        (artifacts / gpkg).write_bytes(gpkg.encode())
    result = subprocess.run(
        [sys.executable, "scripts/stage-gentoo-cell.py",
         f"packages/{package}/package.yaml", str(artifacts), str(stage)],
        cwd=ROOT, capture_output=True, text=True,
    )
    return result, sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*.gpkg.tar"))


def test_publish_stages_each_wave_member_under_its_own_atom(tmp_path):
    # Portage's bintree skips a multi-instance gpkg outside its own category/name.
    result, staged = _stage_cell(
        tmp_path, "cosmic-icon-theme",
        ["cosmic-icons-1.10.0-1.gpkg.tar", "pop-icon-theme-3.5.0-1.gpkg.tar"],
    )
    assert result.returncode == 0, result.stderr
    assert staged == [
        "cosmic-base/cosmic-icons/cosmic-icons-1.10.0-1.gpkg.tar",
        "cosmic-base/pop-icon-theme/pop-icon-theme-3.5.0-1.gpkg.tar",
    ]


def test_publish_stages_a_single_recipe_under_its_atom(tmp_path):
    result, staged = _stage_cell(tmp_path, "cosmic-wallpapers", ["cosmic-wallpapers-1.9.0-1.gpkg.tar"])
    assert result.returncode == 0, result.stderr
    assert staged == ["cosmic-base/cosmic-wallpapers/cosmic-wallpapers-1.9.0-1.gpkg.tar"]


@pytest.mark.parametrize(
    ("gpkgs", "message"),
    [
        (["cosmic-icons-1.10.0-1.gpkg.tar"], "no gpkg for cosmic-base/pop-icon-theme"),
        (
            ["cosmic-icons-1.10.0-1.gpkg.tar", "pop-icon-theme-3.5.0-1.gpkg.tar", "stray-1.0-1.gpkg.tar"],
            "unstaged gpkg(s): stray-1.0-1.gpkg.tar",
        ),
    ],
)
def test_publish_staging_refuses_a_missing_or_unexpected_gpkg(tmp_path, gpkgs, message):
    result, _ = _stage_cell(tmp_path, "cosmic-icon-theme", gpkgs)
    assert result.returncode != 0
    assert message in result.stderr


def test_publish_workflow_stages_through_the_wave_aware_script():
    workflow = (ROOT / ".github/workflows/publish-tideforge-gentoo.yml").read_text(encoding="utf-8")
    assert 'python3 scripts/stage-gentoo-cell.py "$RECIPE" .factory/"$CELL_ID"/artifacts stage' in workflow


def test_clean_install_accepts_a_wave_of_atoms():
    # #1253: a COSMIC wave installs every member as a binary from one binhost.
    script = (ROOT / "scripts/gentoo-clean-install.sh").read_text(encoding="utf-8")
    assert 'ATOMS:-${ATOM:?' in script
    assert 'emerge --pretend --getbinpkg --usepkg "${atoms[@]}"' in script
    assert 'emerge --quiet-build --getbinpkg --usepkg --jobs="$(nproc)" "${atoms[@]}"' in script


def test_gpkg_wave_names_sibling_recipes(tmp_path):
    for name in ("head", "member"):
        (tmp_path / name).mkdir()
    (tmp_path / "member" / "package.yaml").write_text("name: member\n")
    head = dict(TUNA, name="head", outputs={"gpkg": {"category": "cosmic-base", "wave": ["member"]}})
    assert tideforge.gentoo_wave(head) == ["member"]
    head_path = tmp_path / "head" / "package.yaml"
    head_path.write_text(yaml.safe_dump(head))
    assert tideforge.gentoo_wave_recipes(head_path) == [head_path, tmp_path / "member" / "package.yaml"]
    assert tideforge.gentoo_wave(TUNA) == []


@pytest.mark.parametrize("wave", ["member", ["head"], ["a", "a"], [""]])
def test_gpkg_wave_rejects_malformed_lists(wave):
    recipe = dict(TUNA, name="head", outputs={"gpkg": {"category": "cosmic-base", "wave": wave}})
    with pytest.raises(SystemExit):
        tideforge.gentoo_wave(recipe)


def test_gpkg_wave_rejects_a_missing_member(tmp_path):
    (tmp_path / "head").mkdir()
    head = dict(TUNA, name="head", outputs={"gpkg": {"category": "cosmic-base", "wave": ["ghost"]}})
    head_path = tmp_path / "head" / "package.yaml"
    head_path.write_text(yaml.safe_dump(head))
    with pytest.raises(SystemExit):
        tideforge.gentoo_wave_recipes(head_path)


def test_cosmic_idle_renders_as_a_gentoo_cargo_leaf():
    # #1253: Rust leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-idle/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-idle/cosmic-idle-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-build/just" in ebuild
    assert "pop-os/cosmic-idle" in ebuild


def test_cosmic_randr_renders_as_a_gentoo_cargo_leaf():
    # #1253: Rust leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-randr/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-randr/cosmic-randr-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/wayland" in ebuild
    assert "pop-os/cosmic-randr" in ebuild


def test_pop_launcher_renders_as_a_gentoo_cargo_leaf():
    # #1253: launcher backend for cosmic-launcher, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/pop-launcher/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/pop-launcher/pop-launcher-1.10.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "pop-os/launcher" in ebuild


def test_cosmic_notifications_renders_as_a_gentoo_cargo_leaf():
    # #1253: Rust leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-notifications/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-notifications/cosmic-notifications-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-build/just" in ebuild
    assert "pop-os/cosmic-notifications" in ebuild


def test_cosmic_bg_renders_as_a_gentoo_cargo_leaf():
    # #1253: Rust leaf of the COSMIC stack that also links dav1d.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-bg/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-bg/cosmic-bg-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "media-libs/dav1d" in ebuild
    assert "desktop-backgrounds-compat" not in ebuild
    assert "pop-os/cosmic-bg" in ebuild
    assert "v1/same-on-all" in ebuild
    # Upstream's Cargo.toml rust-version; cargo.eclass defaults to 1.71.1.
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_term_renders_as_a_gentoo_cargo_leaf():
    # #1253: terminal leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-term/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-term/cosmic-term-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    # libxkbcommon-dev capability resolves to the Gentoo atom.
    assert "x11-libs/libxkbcommon" in ebuild
    assert "dev-build/just" in ebuild
    assert "pop-os/cosmic-term" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild
    # The icon theme is a separate wave member, not a dependency of this leaf.
    assert "cosmic-icon-theme" not in ebuild
    # Upstream's Cargo.toml rust-version; cargo.eclass defaults to 1.71.1.
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_screenshot_renders_as_a_gentoo_cargo_leaf():
    # #1253: screenshot leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-screenshot/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-screenshot/cosmic-screenshot-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-build/just" in ebuild
    assert "llvm-core/lld" in ebuild
    assert "pop-os/cosmic-screenshot" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild


def test_cosmic_app_library_renders_as_a_gentoo_cargo_leaf():
    # #1253: app library leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-app-library/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-app-library/cosmic-app-library-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/wayland" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "dev-build/just" not in ebuild
    assert "pop-os/cosmic-app-library" in ebuild
    # Direct installs (not `just install`): trixie's just cannot parse the justfile.
    assert "just rootdir=${D}" not in ebuild
    assert "install -Dm0755 target/release/cosmic-app-library ${D}/usr/bin/cosmic-app-library" in ebuild
    # The icon theme is a separate wave member, not a dependency of this leaf.
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_launcher_renders_as_a_gentoo_cargo_leaf():
    # #1253: launcher leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-launcher/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-launcher/cosmic-launcher-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/wayland" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "dev-build/just" in ebuild
    assert "pop-os/cosmic-launcher" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild
    # The icon theme and pop-launcher are separate wave members.
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_osd_renders_as_a_gentoo_cargo_leaf():
    # #1253: on-screen display leaf of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-osd/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-osd/cosmic-osd-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/libinput" in ebuild
    assert "media-video/pipewire" in ebuild
    assert "media-libs/libpulse" in ebuild
    assert "pop-os/cosmic-osd" in ebuild
    assert "polkit-agent-helper-1=/usr/lib/polkit-1/polkit-agent-helper-1" in ebuild
    # The icon theme is a separate wave member, not a dependency of this leaf.
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_panel_renders_as_a_gentoo_cargo_leaf():
    # #1253: panel of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-panel/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-panel/cosmic-panel-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/wayland" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "pop-os/cosmic-panel" in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_cosmic_osk_renders_as_a_gentoo_cargo_leaf():
    # #1253: on-screen keyboard of the COSMIC stack, built from the vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-osk/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-osk/cosmic-osk-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "virtual/libudev" in ebuild
    assert "pop-os/cosmic-osk" in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_gentoo_maps_libinput_and_gbm_capabilities():
    # #1253: cosmic-comp and friends need these capabilities on Gentoo.
    catalog = yaml.safe_load((ROOT / "manifests/package-factory.yaml").read_text(encoding="utf-8"))["dependency_catalog"]
    assert catalog["libinput-dev"]["gentoo"] == ["dev-libs/libinput"]
    assert catalog["gbm-dev"]["gentoo"] == ["media-libs/mesa"]


def _files_check(tmp_path, listing):
    return subprocess.run(
        ["bash", "-c", f'source "{ROOT}/scripts/gentoo-files-check.sh"; check_installed_files "$1"', "x", listing],
        env={"ROOT_DIR": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )


def test_files_check_expands_wildcard_paths(tmp_path):
    icon = tmp_path / "usr/share/icons/hicolor/scalable/apps"
    icon.mkdir(parents=True)
    (icon / "app.svg").write_text("x")
    wild = "usr/share/icons/hicolor/*/apps/app.svg"
    assert _files_check(tmp_path, wild).returncode == 0
    assert _files_check(tmp_path, "usr/share/icons/hicolor/*/apps/none.svg").returncode != 0
    assert _files_check(tmp_path, "usr/share/icons/hicolor/scalable/apps/app.svg").returncode == 0
    assert _files_check(tmp_path, "usr/missing").returncode != 0


def test_gentoo_maps_remaining_cosmic_capabilities():
    # #1253: capabilities needed by cosmic-comp, cosmic-applets,
    # cosmic-settings-daemon, cosmic-greeter, and cosmic-initial-setup.
    catalog = yaml.safe_load((ROOT / "manifests/package-factory.yaml").read_text(encoding="utf-8"))["dependency_catalog"]
    assert catalog["cmake"]["gentoo"] == ["dev-build/cmake"]
    assert catalog["pipewire-dev"]["gentoo"] == ["media-video/pipewire"]
    assert catalog["pixman-dev"]["gentoo"] == ["x11-libs/pixman"]
    assert catalog["libdisplay-info-dev"]["gentoo"] == ["media-libs/libdisplay-info"]
    assert catalog["dbus-dev"]["gentoo"] == ["sys-apps/dbus"]
    assert catalog["pam-dev"]["gentoo"] == ["sys-libs/pam"]


def test_cosmic_files_renders_as_a_gentoo_cargo_leaf():
    # #1253: file manager leaf of the COSMIC stack, built from vendored upstream source.
    recipe = yaml.safe_load((ROOT / "packages/cosmic-files/package.yaml").read_text(encoding="utf-8"))
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-files/cosmic-files-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "dev-libs/glib:2" in ebuild
    assert "virtual/pkgconfig" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "dev-build/just" in ebuild
    assert "pop-os/cosmic-files" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")


def test_gh_report_failure_escapes_annotation(tmp_path):
    log = tmp_path / "failure.log"
    log.write_text("100% broken\nsecond line\r\nthird\n")
    summary = tmp_path / "summary.md"
    result = subprocess.run(
        ["bash", "-c", f'source "{ROOT}/scripts/gh-annotate.sh"; gh_report_failure "gentoo build failed (a/b)" "$1"', "x", str(log)],
        env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(summary)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    lines = result.stdout.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("::error title=gentoo build failed (a/b)::")
    assert lines[0].endswith("100%25 broken%0Asecond line%0D%0Athird")
    assert "100% broken" in summary.read_text()


def test_gh_report_failure_without_log_is_silent(tmp_path):
    result = subprocess.run(
        ["bash", "-c", f'source "{ROOT}/scripts/gh-annotate.sh"; gh_report_failure t "$1"', "x", str(tmp_path / "none")],
        env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True,
    )
    assert result.returncode == 0 and result.stdout == ""


def test_gh_report_failure_escapes_title_and_fences(tmp_path):
    log = tmp_path / "failure.log"
    log.write_text("a ``` b\n")
    summary = tmp_path / "summary.md"
    result = subprocess.run(
        ["bash", "-c", f'source "{ROOT}/scripts/gh-annotate.sh"; gh_report_failure "x: a,b" "$1"', "x", str(log)],
        env={"PATH": "/usr/bin:/bin", "GITHUB_STEP_SUMMARY": str(summary)},
        capture_output=True, text=True,
    )
    assert result.stdout.startswith("::error title=x%3A a%2Cb::")
    assert "a ` `` b" in summary.read_text()


def test_fail_step_without_portage_dir_writes_failure_log(tmp_path):
    script = (ROOT / "scripts/gentoo-build-cell.sh").read_text()
    start = script.index("fail_step() {")
    body = script[start:script.index("\n}\n", start) + 3]
    body = body.replace("/var/tmp/portage", str(tmp_path / "missing")).replace("/work/failure.log", str(tmp_path / "failure.log"))
    result = subprocess.run(
        ["bash", "-c", f'set -euo pipefail; atoms=(a/b); {body}\nfail_step onlydeps'],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "emerge onlydeps failed for a/b (no build.log)" in (tmp_path / "failure.log").read_text()


def test_gpkg_branch_reports_failure_and_keeps_exit_status(tmp_path):
    script = (ROOT / "scripts/run-package-factory-cell.sh").read_text()
    start = script.index('    rm -f "$root/failure.log"')
    end = script.index('exit "$status"', start)
    end = script.index("\n    fi\n", end) + len("\n    fi\n")
    body = script[start:end]
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "docker").write_text("#!/bin/sh\nprintf 'boom 100%%\\nline2\\n' > \"$FAKE_ROOT/failure.log\"\nexit 7\n")
    (stub / "docker").chmod(0o755)
    root = tmp_path / "root"
    root.mkdir()
    result = subprocess.run(
        ["bash", "-c", f'set -eEuo pipefail; cd "{ROOT}"; root="$FAKE_ROOT"; image=img; atoms=(a/b); {body}\necho unreachable'],
        capture_output=True, text=True,
        env={"PATH": f"{stub}:/usr/bin:/bin", "FAKE_ROOT": str(root)},
    )
    assert result.returncode == 7
    assert "unreachable" not in result.stdout
    assert "::error title=gentoo build failed (a/b)::boom 100%25%0Aline2" in result.stdout


def test_fail_step_uses_captured_output_file(tmp_path):
    script = (ROOT / "scripts/gentoo-build-cell.sh").read_text()
    start = script.index("fail_step() {")
    body = script[start:script.index("\n}\n", start) + 3]
    body = body.replace("/work/failure.log", str(tmp_path / "failure.log"))
    out = tmp_path / "out.txt"
    out.write_text("!!! bad ebuild\nKeyError: 'x'\n")
    result = subprocess.run(
        ["bash", "-c", f'set -euo pipefail; atoms=(a/b); {body}\nfail_step manifest "$1"', "x", str(out)],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "KeyError: 'x'" in (tmp_path / "failure.log").read_text()


def _run_onlydeps_block(tmp_path, with_build_log):
    script = (ROOT / "scripts/gentoo-build-cell.sh").read_text()
    start = script.index("fail_step() {")
    fail_step = script[start:script.index("\n}\n", start) + 3]
    block_start = script.index("onlydeps_out=$(mktemp)")
    block = script[block_start:script.index("# The package itself", block_start)]
    portage = tmp_path / "portage"
    portage.mkdir()
    if with_build_log:
        (portage / "cat" / "pkg").mkdir(parents=True)
        (portage / "cat" / "pkg" / "build.log").write_text("build.log says: cargo failed\n")
    failure = tmp_path / "failure.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "emerge").write_text(
        "#!/bin/sh\necho '!!! All ebuilds that could satisfy \"dev-lang/rust-bin-1.99\" have been masked.'\n"
        "echo 'stderr: (dependency required by \"tuna-desktop\")' >&2\nexit 1\n"
    )
    (bin_dir / "emerge").chmod(0o755)
    text = (fail_step + block).replace("/var/tmp/portage", str(portage)).replace("/work/failure.log", str(failure))
    result = subprocess.run(
        ["bash", "-c", f'set -euo pipefail; atoms=(a/b); targets=(a/b::tunaos); jobs=1; {text}\necho unreachable'],
        capture_output=True, text=True,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "TMPDIR": str(tmp_path)},
    )
    return result, failure


def test_onlydeps_failure_without_build_log_reports_emerge_output(tmp_path):
    result, failure = _run_onlydeps_block(tmp_path, with_build_log=False)
    assert result.returncode == 1
    assert "unreachable" not in result.stdout
    text = failure.read_text()
    assert "have been masked" in text
    assert "dependency required by" in text
    assert "(no build.log)" not in text


def test_onlydeps_failure_with_build_log_reports_build_log(tmp_path):
    result, failure = _run_onlydeps_block(tmp_path, with_build_log=True)
    assert result.returncode == 1
    text = failure.read_text()
    assert "build.log says: cargo failed" in text
    assert "have been masked" not in text
    assert list(tmp_path.glob("tmp.*")) == []


def test_category_registration_writes_sorted_unique_categories(tmp_path):
    for script in ("scripts/gentoo-build-cell.sh", "scripts/gentoo-clean-install.sh"):
        text = (ROOT / script).read_text()
        assert "/etc/portage/categories" in text, script
    assert "/work/overlay/profiles/categories" in (ROOT / "scripts/gentoo-build-cell.sh").read_text()
    for atoms in (["gui-wm/b", "cosmic-base/a", "cosmic-base/c"], ["cosmic-base/a"]):
        for script in ("scripts/gentoo-build-cell.sh", "scripts/gentoo-clean-install.sh"):
            out = tmp_path / "categories"
            out.write_text("")
            lines = [
                ln.strip() for ln in (ROOT / script).read_text().splitlines()
                if ln.startswith("printf") and ">> /etc/portage/categories" in ln
            ]
            assert lines, script
            cmd = lines[0].replace("/etc/portage/categories", str(out))
            subprocess.run(["bash", "-c", f"atoms=({' '.join(atoms)}); {cmd}"], check=True)
            assert out.read_text().split() == sorted({a.split('/')[0] for a in atoms})
    overlay_lines = [
        ln.strip() for ln in (ROOT / "scripts/gentoo-build-cell.sh").read_text().splitlines()
        if ln.startswith("printf") and "/work/overlay/profiles/categories" in ln
    ]
    assert overlay_lines
    overlay_out = tmp_path / "overlay_categories"
    overlay_out.write_text("cosmic-base\nx11-misc\n")
    overlay_cmd = overlay_lines[0].replace("/work/overlay/profiles/categories", str(overlay_out))
    subprocess.run(["bash", "-c", f"atoms=(gui-wm/b cosmic-base/a); {overlay_cmd}"], check=True)
    assert overlay_out.read_text().splitlines() == ["cosmic-base", "gui-wm", "x11-misc"]


def test_xdg_desktop_portal_cosmic_renders_as_a_gentoo_cargo_leaf():
    # #1253: XDG desktop portal backend of the COSMIC stack, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/xdg-desktop-portal-cosmic/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/xdg-desktop-portal-cosmic/xdg-desktop-portal-cosmic-1.9.0.ebuild"]
    assert "inherit cargo" in ebuild
    assert "media-video/pipewire" in ebuild
    assert "media-libs/mesa" in ebuild
    assert "media-libs/gstreamer" in ebuild
    assert "dev-libs/glib:2" in ebuild
    assert "pop-os/xdg-desktop-portal-cosmic" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    # The epoch-1.9.0 Cargo.lock has no udev/input crates, and gstreamer is only
    # a dev-dependency, so none of these belong in the runtime or build deps.
    for unused in ("virtual/libudev", "dev-libs/libinput", "media-libs/gst-plugins-base"):
        assert unused not in ebuild
    rdepend = ebuild.split("RDEPEND=", 1)[1].split("\nDEPEND=", 1)[0]
    assert "media-libs/gstreamer" not in rdepend


def test_xdg_desktop_portal_cosmic_gentoo_build_finds_libclang_for_bindgen():
    # libspa-sys/pipewire-sys run bindgen, whose clang-sys does not search
    # Gentoo's slotted /usr/lib/llvm/<N>/lib64; the CI cell died with
    # "Unable to find libclang". The fix is Gentoo-only: other targets render
    # without it.
    recipe = yaml.safe_load(
        (ROOT / "packages/xdg-desktop-portal-cosmic/package.yaml").read_text(encoding="utf-8")
    )
    ebuild = tideforge.render(recipe, "gentoo")[
        "cosmic-base/xdg-desktop-portal-cosmic/xdg-desktop-portal-cosmic-1.9.0.ebuild"
    ]
    assert "llvm-core/clang" in ebuild.split("BDEPEND=", 1)[1]
    assert "export LIBCLANG_PATH=" in ebuild
    assert "/usr/lib/llvm/" in ebuild
    assert ebuild.index("export LIBCLANG_PATH=") < ebuild.index("cargo build --release")
    for target in ("el10", "alma10", "alma10-kitten", "debian", "ubuntu", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any("LIBCLANG_PATH" in text for text in rendered.values()), target


def test_cosmic_comp_renders_as_a_gentoo_cargo_leaf():
    # #1253: Wayland compositor of the COSMIC stack, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-comp/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-comp/cosmic-comp-1.9.0.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    assert "sys-auth/seatd" in ebuild
    assert "x11-base/xwayland" in ebuild
    assert "make install" in ebuild
    assert "cosmic-icon-theme" not in ebuild
    assert ebuild.index("unset CARGO_BUILD_TARGET") < ebuild.index("cargo build --release")
    assert ebuild.index("export CARGO_TARGET_DIR=") < ebuild.index("cargo build --release")
    assert ebuild.index("export LIBCLANG_PATH=") < ebuild.index("cargo build --release")
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any(
            "LIBCLANG_PATH" in text or "CARGO_TARGET_DIR" in text
            for text in rendered.values()
        ), target


def test_cosmic_settings_daemon_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC settings daemon leaf cell, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-settings-daemon/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-settings-daemon/cosmic-settings-daemon-1.9.0.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    assert "sys-power/acpid" in ebuild
    assert "x11-themes/sound-theme-freedesktop" in ebuild
    assert "make install" in ebuild
    assert ebuild.index("unset CARGO_BUILD_TARGET") < ebuild.index("cargo build --release")
    assert ebuild.index("export CARGO_TARGET_DIR=") < ebuild.index("cargo build --release")
    assert ebuild.index("export LIBCLANG_PATH=") < ebuild.index("cargo build --release")
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any(
            "LIBCLANG_PATH" in text or "CARGO_TARGET_DIR" in text
            for text in rendered.values()
        ), target


def test_cosmic_settings_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC settings app leaf cell, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-settings/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-settings/cosmic-settings-1.9.0.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    build = ebuild.index("cargo build --release")
    assert ebuild.index("unset CARGO_BUILD_TARGET") < build
    assert ebuild.index("export CARGO_TARGET_DIR=") < build
    assert ebuild.index("export LIBCLANG_PATH=") < build
    assert "just rootdir=${D} install" in ebuild
    # Sibling COSMIC packages stay out until the cosmic-session wave.
    for sibling in ("cosmic-icon-theme", "cosmic-settings-daemon", "cosmic-randr"):
        assert sibling not in ebuild, sibling
    # Ordinary ::gentoo packages providing what the app launches or reads.
    runtime = recipe["dependencies"]["runtime"]["targets"]["gentoo"]
    for atom in (
        "net-misc/networkmanager",
        "gnome-extra/nm-applet",  # nm-connection-editor
        "net-vpn/networkmanager-openvpn",
        "sys-power/power-profiles-daemon",  # EL's ppd-service
        "x11-misc/xkeyboard-config",
        "sys-auth/polkit",  # pkexec
        "sys-apps/pciutils",  # lspci
        "dev-util/desktop-file-utils",  # update-desktop-database
        "dev-libs/glib",  # gsettings
    ):
        assert atom in runtime, atom
        assert atom in ebuild, atom
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any(
            "LIBCLANG_PATH" in text or "CARGO_TARGET_DIR" in text
            for text in rendered.values()
        ), target


def test_cosmic_workspaces_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC workspaces overview leaf cell, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-workspaces/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-workspaces/cosmic-workspaces-1.9.0.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    assert "pop-os/cosmic-workspaces-epoch" in ebuild
    assert "dev-build/make" in ebuild
    assert "x11-libs/libxkbcommon" in ebuild
    assert "make install" in ebuild
    build = ebuild.index("cargo build --release")
    assert ebuild.index("unset CARGO_BUILD_TARGET") < build
    assert ebuild.index("export CARGO_TARGET_DIR=") < build
    for sibling in ("cosmic-comp", "cosmic-icon-theme"):
        assert f"cosmic-base/{sibling}" not in ebuild and f"\t{sibling}" not in ebuild
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any("CARGO_TARGET_DIR" in text for text in rendered.values()), target


def test_cosmic_applets_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC panel applets leaf cell, built from vendored upstream source.
    recipe = yaml.safe_load(
        (ROOT / "packages/cosmic-applets/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    files = tideforge.render(recipe, "gentoo")
    ebuild = files["cosmic-base/cosmic-applets/cosmic-applets-1.9.0.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    assert "pop-os/cosmic-applets" in ebuild
    assert "media-libs/libpulse" in ebuild
    assert "sys-apps/dbus" in ebuild
    assert "just rootdir=" in ebuild
    build = ebuild.index("cargo build --release")
    assert ebuild.index("unset CARGO_BUILD_TARGET") < build
    assert ebuild.index("export CARGO_TARGET_DIR=") < build
    assert ebuild.index("export LIBCLANG_PATH=") < build
    assert ebuild.index("patch -p1 < patches/cosmic-applets-relative-symlink.patch") < build
    for sibling in ("cosmic-panel", "cosmic-icon-theme"):
        assert f"cosmic-base/{sibling}" not in ebuild and f"\t{sibling} " not in ebuild
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any(
            "LIBCLANG_PATH" in text or "CARGO_TARGET_DIR" in text
            for text in rendered.values()
        ), target


def _render_cosmic_gentoo_leaf(name, version):
    recipe = yaml.safe_load(
        (ROOT / f"packages/{name}/package.yaml").read_text(encoding="utf-8")
    )
    assert "gentoo" in recipe["targets"]
    tideforge.validate(recipe, "gentoo")
    ebuild = tideforge.render(recipe, "gentoo")[f"cosmic-base/{name}/{name}-{version}.ebuild"]
    assert ebuild.index('RUST_MIN_VER="1.93"') < ebuild.index("inherit cargo")
    assert f"pop-os/{name}" in ebuild
    build = ebuild.index("cargo build --release")
    assert ebuild.index("unset CARGO_BUILD_TARGET") < build
    assert ebuild.index("export CARGO_TARGET_DIR=") < build
    # Sibling COSMIC packages stay out until the cosmic-session wave.
    runtime = recipe["dependencies"]["runtime"]["targets"]["gentoo"]
    assert not [atom for atom in runtime if "cosmic" in atom]
    for target in ("el10", "alma10", "alma10-kitten", "ubuntu", "debian", "trixie"):
        rendered = tideforge.render(recipe, target)
        assert not any(
            "CARGO_TARGET_DIR" in text or "system-login" in text for text in rendered.values()
        ), target
    return ebuild, runtime


def test_cosmic_session_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC session manager leaf cell.
    ebuild, runtime = _render_cosmic_gentoo_leaf("cosmic-session", "1.9.0")
    assert "just rootdir=${D} install" in ebuild
    for atom in ("sys-apps/dbus", "sys-apps/systemd", "gnome-base/dconf", "x11-misc/xdg-user-dirs"):
        assert atom in runtime, atom


def test_cosmic_greeter_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC greeter leaf cell; greetd comes from ::gentoo.
    ebuild, runtime = _render_cosmic_gentoo_leaf("cosmic-greeter", "1.10.0")
    assert ebuild.index("export LIBCLANG_PATH=") < ebuild.index("cargo build --release")
    assert ebuild.index("patch -d packaging -p2") < ebuild.index("cargo build --release")
    for payload in ("sysusers.d/cosmic-greeter.conf", "tmpfiles.d/cosmic-greeter.conf"):
        assert payload in ebuild, payload
    for atom in ("gui-libs/greetd", "sys-apps/dbus", "sys-libs/pam"):
        assert atom in runtime, atom
    # Gentoo overwrites the staged Debian PAM file, after installing it.
    heredoc = 'cat > "${D}/etc/pam.d/cosmic-greeter" <<\'PAM_EOF\'\n'
    assert ebuild.index("packaging/cosmic-greeter.pam") < ebuild.index(heredoc)
    pam = ebuild.split(heredoc)[1].split("\nPAM_EOF")[0]
    assert "@include" not in pam and "common-" not in pam
    for stack in ("auth", "account", "password", "session"):
        assert any(
            line.split() == [stack, "include", "system-login"] for line in pam.splitlines()
        ), stack


def test_cosmic_initial_setup_renders_as_a_gentoo_cargo_leaf():
    # #1253: COSMIC first-run setup leaf cell.
    ebuild, runtime = _render_cosmic_gentoo_leaf("cosmic-initial-setup", "1.9.0")
    assert ebuild.index("patch -p1 < patches/cosmic-initial-setup-aws-lc") < ebuild.index(
        "cargo build --release"
    )
    assert "dev-build/cmake" in ebuild
    assert "just rootdir=${D} prefix=/usr install" in ebuild
    for atom in ("sys-auth/polkit", "x11-themes/hicolor-icon-theme"):
        assert atom in runtime, atom
