"""Tests for the single-recipe TunaOS package renderer."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("tideforge", ROOT / "scripts" / "tideforge.py")
assert SPEC and SPEC.loader
tideforge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tideforge)


@pytest.fixture
def recipe() -> dict:
    return {
        "schema": 1,
        "name": "hello-tuna",
        "version": "1.2.3",
        "release": 1,
        "summary": "Hello Tuna",
        "description": "A test package.",
        "license": "Apache-2.0",
        "source": {"url": "https://example.com/hello-tuna-1.2.3.tar.gz", "sha256": "a" * 64},
        "build_system": "meson",
        "dependencies": {"build": {"common": ["meson"], "targets": {"el10": ["gcc"], "ubuntu": ["ninja-build"]}}},
        "files": {"common": ["usr/bin/hello-tuna"]},
        "targets": ["el10", "ubuntu", "debian"],
    }


@pytest.fixture
def native_recipe(recipe, tmp_path, monkeypatch):
    patch = tmp_path / "packages/hello-tuna/patches/tuna.patch"
    patch.parent.mkdir(parents=True)
    patch.write_text("--- a/message\n+++ b/message\n@@ -1 +1 @@\n-ubuntu\n+tuna\n")
    monkeypatch.setattr(tideforge, "ROOT", tmp_path)
    recipe["targets"] = ["ubuntu"]
    recipe["release"] = "0ubuntu1+tuna1"
    recipe["source"]["url"] = "https://example.invalid/hello-tuna_1.2.3.orig.tar.xz"
    recipe["sources"] = [
        {"url": "https://example.invalid/hello-tuna_1.2.3-0ubuntu1.debian.tar.xz",
         "sha256": "b" * 64, "destination": ".", "strip_components": 0},
        {"url": "https://example.invalid/hello-tuna_1.2.3-0ubuntu1.dsc",
         "sha256": "c" * 64, "destination": ".tuna-source/hello-tuna_1.2.3-0ubuntu1.dsc",
         "extract": False},
    ]
    recipe["outputs"] = {"deb": {"native_source": {
        "version": "1.2.3-0ubuntu1", "suite": "resolute",
        "dsc": "hello-tuna_1.2.3-0ubuntu1.dsc",
        "debian_tar": "hello-tuna_1.2.3-0ubuntu1.debian.tar.xz",
        "patch": {"path": patch.relative_to(tmp_path).as_posix(),
                  "sha256": hashlib.sha256(patch.read_bytes()).hexdigest()},
    }}}
    return recipe


def test_native_renderer_emits_only_patch_and_parseable_downstream_changelog(
    native_recipe, tmp_path
):
    tideforge.validate(native_recipe, "ubuntu")
    rendered = tideforge.render(native_recipe, "ubuntu")
    assert set(rendered) == {"debian/patches/tuna.patch", "native-changelog"}
    assert hashlib.sha256(rendered["debian/patches/tuna.patch"].encode()).hexdigest() == \
        native_recipe["outputs"]["deb"]["native_source"]["patch"]["sha256"]
    changelog = tmp_path / "changelog"
    changelog.write_text(rendered["native-changelog"])
    for field, expected in [("Source", "hello-tuna"), ("Version", "1.2.3-0ubuntu1+tuna1"),
                            ("Distribution", "resolute")]:
        result = subprocess.run(
            ["dpkg-parsechangelog", "-l", str(changelog), "-S", field],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


def test_native_renderer_without_downstream_patch_emits_only_changelog(native_recipe):
    del native_recipe["outputs"]["deb"]["native_source"]["patch"]

    tideforge.validate(native_recipe, "ubuntu")

    assert set(tideforge.render(native_recipe, "ubuntu")) == {"native-changelog"}


def test_native_changelog_entry_describes_the_recipes_own_patch(native_recipe, tmp_path):
    native = native_recipe["outputs"]["deb"]["native_source"]
    patch = tmp_path / native["patch"]["path"]
    patch.write_text("Subject: [PATCH] a11y: say what this patch does\n\n" + patch.read_text())
    native["patch"]["sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()

    changelog = tideforge.render(native_recipe, "ubuntu")["native-changelog"]

    assert "\n  * a11y: say what this patch does\n" in changelog
    assert "password" not in changelog


@pytest.mark.parametrize("value", ["yes", 1, None])
def test_native_nocheck_must_be_a_boolean(native_recipe, value):
    native_recipe["outputs"]["deb"]["native_source"]["nocheck"] = value
    with pytest.raises(SystemExit):
        tideforge.validate(native_recipe, "ubuntu")


@pytest.mark.parametrize("defect", [
    "version", "release", "suite", "target", "missing-closure", "filtered-closure",
    "debian-destination", "debian-strip", "descriptor-extraction",
    "descriptor-destination", "orig-filename", "patch-digest", "patch-path", "patch-null",
])
def test_native_source_contract_refuses_invalid_inputs(native_recipe, defect):
    native = native_recipe["outputs"]["deb"]["native_source"]
    if defect == "version":
        native["version"] = "1.2.4-0ubuntu1"
    elif defect == "release":
        native_recipe["release"] = "0ubuntu1+tuna0"
    elif defect == "suite":
        native["suite"] = "unstable"
    elif defect == "target":
        native_recipe["targets"].append("debian")
    elif defect == "missing-closure":
        native_recipe["sources"].pop()
    elif defect == "filtered-closure":
        native_recipe["sources"][0]["targets"] = ["ubuntu"]
    elif defect == "debian-destination":
        native_recipe["sources"][0]["destination"] = "vendor"
    elif defect == "debian-strip":
        native_recipe["sources"][0]["strip_components"] = 1
    elif defect == "descriptor-extraction":
        native_recipe["sources"][1]["extract"] = True
    elif defect == "descriptor-destination":
        native_recipe["sources"][1]["destination"] = "descriptor.dsc"
    elif defect == "orig-filename":
        native_recipe["source"]["url"] = "https://example.invalid/repacked.tar.xz"
    elif defect == "patch-digest":
        native["patch"]["sha256"] = "0" * 64
    elif defect == "patch-path":
        native["patch"]["path"] = "packages/other/patches/tuna.patch"
    elif defect == "patch-null":
        native["patch"] = None
    with pytest.raises(SystemExit):
        tideforge.validate(native_recipe, "ubuntu")


@pytest.fixture
def upstream_recipe(recipe):
    """elementary's shape: a release-tag archive plus its deb-packaging commit."""
    commit = "d" * 40
    recipe["targets"] = ["ubuntu"]
    recipe["release"] = "tuna1"
    recipe["source"]["url"] = "https://github.com/elementary/hello-tuna/archive/refs/tags/1.2.3.tar.gz"
    recipe["sources"] = [{
        "url": f"https://github.com/elementary/hello-tuna/archive/{commit}.tar.gz",
        "sha256": "b" * 64, "filename": "hello-tuna-deb-packaging.tar.gz",
        "destination": ".", "strip_components": 1,
    }]
    recipe["outputs"] = {"deb": {"upstream_packaging": {
        "suite": "resolute", "format": "3.0 (native)",
        "debian_tree": "hello-tuna-deb-packaging.tar.gz",
    }}}
    return recipe


@pytest.mark.parametrize("source_format, version", [
    ("3.0 (native)", "1.2.3+tuna1"),
    ("3.0 (quilt)", "1.2.3-0tuna1"),
    ("1.0", "1.2.3+tuna1"),
])
def test_upstream_packaging_renders_only_a_parseable_changelog_entry(
    upstream_recipe, tmp_path, source_format, version
):
    upstream_recipe["outputs"]["deb"]["upstream_packaging"]["format"] = source_format
    tideforge.validate(upstream_recipe, "ubuntu")
    rendered = tideforge.render(upstream_recipe, "ubuntu")
    assert set(rendered) == {"native-changelog"}
    changelog = tmp_path / "changelog"
    changelog.write_text(rendered["native-changelog"])
    for field, expected in [("Source", "hello-tuna"), ("Version", version),
                            ("Distribution", "resolute")]:
        result = subprocess.run(
            ["dpkg-parsechangelog", "-l", str(changelog), "-S", field],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


@pytest.mark.parametrize("target, suite", [
    ("ubuntu", "resolute"), ("trixie", "trixie"), ("debian", "sid"),
])
def test_upstream_packaging_changelog_names_the_suite_of_the_target_built(
    upstream_recipe, target, suite
):
    """flounder and flounder-sid rebuild the same upstream packaging (#1645)."""
    upstream_recipe["targets"] = ["ubuntu", "trixie", "debian"]
    tideforge.validate(upstream_recipe, target)
    changelog = tideforge.render(upstream_recipe, target)["native-changelog"]
    assert changelog.startswith(f"hello-tuna (1.2.3+tuna1) {suite}; ")


@pytest.mark.parametrize("name", [
    "elementary-default-settings", "io.elementary.bluetooth-daemon", "io.elementary.stylesheet",
])
def test_pantheon_leaf_packages_build_for_both_debian_suites(name):
    recipe = yaml.safe_load((ROOT / "packages" / name / "package.yaml").read_text())
    for target, suite in (("trixie", "trixie"), ("debian", "sid")):
        assert target in recipe["targets"]
        tideforge.validate(recipe, target)
        assert f") {suite}; " in tideforge.render(recipe, target)["native-changelog"]


@pytest.mark.parametrize("name", [
    "pantheon-files",
    "pantheon-photos",
])
def test_pantheon_apps_build_for_trixie(name):
    recipe = yaml.safe_load((ROOT / "packages" / name / "package.yaml").read_text())
    assert "trixie" in recipe["targets"]
    tideforge.validate(recipe, "trixie")
    assert ") trixie; " in tideforge.render(recipe, "trixie")["native-changelog"]


@pytest.mark.parametrize("name, peers", [
    ("gala", []),
    ("pantheon-wayland-1", ["gala"]),
    ("io.elementary.settings-daemon", []),
    ("io.elementary.session-settings", ["gala"]),
    ("io.elementary.wingpanel", ["gala"]),
    ("io.elementary.dock", ["gala"]),
    ("io.elementary.portals", ["gala", "pantheon-wayland-1"]),
    ("io.elementary.notifications", ["gala"]),
    ("pantheon-agent-polkit", ["gala", "pantheon-wayland-1"]),
    ("io.elementary.terminal", []),
    ("io.elementary.settings", []),
])
def test_pantheon_shell_and_session_build_for_sid(name, peers):
    """sid has mutter 51, so it takes the gala 9 line (#1645).

    Nothing of the set is served in the sid index, so each cell builds the
    siblings it needs.
    """
    path = ROOT / "packages" / name / "package.yaml"
    recipe = yaml.safe_load(path.read_text())
    assert "debian" in recipe["targets"]
    tideforge.validate(recipe, "debian")
    assert ") sid; " in tideforge.render(recipe, "debian")["native-changelog"]
    assert tideforge.cell_peer_recipes(path, "debian") == [
        ROOT / "packages" / peer / "package.yaml" for peer in peers
    ]


def test_sid_wingpanel_gets_the_mutter_51_patch_its_rules_apply():
    """debian/rules patches the tree from patches/ where libmutter-51 is found."""
    sources = _gala("io.elementary.wingpanel")["sources"]
    [patch] = [item for item in sources if item["filename"] == "wingpanel-mutter51.patch"]
    assert "debian" in patch["targets"]


_WINGPANEL_PEERS = ["gala", "io.elementary.wingpanel"]


@pytest.mark.parametrize("name, peers", [
    ("io.elementary.panel.bluetooth", [*_WINGPANEL_PEERS, "io.elementary.bluetooth-daemon"]),
    ("io.elementary.panel.datetime", _WINGPANEL_PEERS),
    ("io.elementary.panel.keyboard-sid", _WINGPANEL_PEERS),
    ("io.elementary.panel.network", _WINGPANEL_PEERS),
    ("io.elementary.panel.nightlight", _WINGPANEL_PEERS),
    ("io.elementary.panel.notifications", [*_WINGPANEL_PEERS, "io.elementary.notifications"]),
    ("io.elementary.panel.power", _WINGPANEL_PEERS),
    ("io.elementary.panel.sound", _WINGPANEL_PEERS),
    ("io.elementary.quick-settings", [*_WINGPANEL_PEERS, "io.elementary.settings-daemon"]),
    ("io.elementary.applications-menu", [*_WINGPANEL_PEERS, "io.elementary.settings"]),
    ("io.elementary.initial-setup", ["gala", "pantheon-wayland-1"]),
    ("io.elementary.greeter", ["gala", "io.elementary.settings-daemon"]),
    ("pantheon-files", []),
    ("pantheon-photos", []),
    ("io.elementary.tasks-sid", []),
    ("maya-calendar", []),
])
def test_pantheon_indicators_menus_and_apps_build_for_sid(name, peers):
    """The rest of the set on sid, each cell building what sid does not serve (#1645)."""
    path = ROOT / "packages" / name / "package.yaml"
    recipe = yaml.safe_load(path.read_text())
    assert "debian" in recipe["targets"]
    tideforge.validate(recipe, "debian")
    assert ") sid; " in tideforge.render(recipe, "debian")["native-changelog"]
    assert tideforge.cell_peer_recipes(path, "debian") == [
        ROOT / "packages" / peer / "package.yaml" for peer in peers
    ]


@pytest.mark.parametrize("name", ["io.elementary.panel.keyboard", "io.elementary.tasks"])
def test_sid_only_recipes_build_the_same_snapshot_as_the_shared_ones(name):
    """sid lacks a dependency of each; ubuntu's build stays as it was (#1645)."""
    shared, sid = _gala(name), _gala(f"{name}-sid")
    assert "debian" not in shared["targets"]
    assert sid["targets"] == ["debian"]
    assert sid["outputs"]["deb"]["upstream_packaging"]["source"] == name
    for field in ("version", "release", "source", "sources"):
        assert sid[field] == shared[field]


def _sid_patch_lines(name):
    recipe = _gala(name)
    return [
        line
        for patch in recipe["outputs"]["deb"]["upstream_packaging"]["patches"]
        for line in (ROOT / patch["path"]).read_text().splitlines()
    ]


def test_sid_tasks_does_not_build_depend_on_the_removed_libgdata():
    assert "-               libgdata-dev," in _sid_patch_lines("io.elementary.tasks-sid")


def test_sid_keyboard_shows_the_layout_with_tecla(tmp_path):
    """sid has no gkbd-capplet; tecla takes the same layout<TAB>variant argument."""
    lines = _sid_patch_lines("io.elementary.panel.keyboard-sid")
    assert "-  gkbd-capplet," in lines and "+  tecla," in lines
    source = tmp_path / "src" / "PopoverWidget.vala"
    source.parent.mkdir()
    source.write_text(
        'string command = "gkbd-keyboard-display \\"--layout=" + get_current_with_variant () + "\\"";\n'
    )
    recipe_lines = [line[2:] for line in lines if line.startswith("+\t") and "dh_auto" not in line]
    assert recipe_lines
    for command in recipe_lines:
        subprocess.run(["sh", "-ec", command], cwd=tmp_path, check=True)
    assert source.read_text() == (
        'string command = "tecla \\"" + get_current_with_variant () + "\\"";\n'
    )


@pytest.mark.parametrize("defect", [
    "both-modes", "suite", "target", "format", "release", "version", "no-closure",
    "two-closures", "tree-name", "tree-destination", "tree-strip", "tree-filtered",
    "other-repository", "branch-packaging", "untagged-source",
])
def test_upstream_packaging_contract_refuses_invalid_inputs(upstream_recipe, defect):
    upstream = upstream_recipe["outputs"]["deb"]["upstream_packaging"]
    tree = upstream_recipe["sources"][0]
    if defect == "both-modes":
        upstream_recipe["outputs"]["deb"]["native_source"] = {}
    elif defect == "suite":
        upstream["suite"] = "noble"
    elif defect == "target":
        upstream_recipe["targets"] = ["ubuntu", "noble"]
    elif defect == "format":
        upstream["format"] = "2.0"
    elif defect == "release":
        upstream_recipe["release"] = "tuna0"
    elif defect == "version":
        upstream_recipe["version"] = "1.2.3-1"
        upstream_recipe["source"]["url"] = upstream_recipe["source"]["url"].replace("1.2.3", "1.2.3-1")
    elif defect == "no-closure":
        upstream_recipe["sources"] = []
    elif defect == "two-closures":
        upstream_recipe["sources"].append(dict(tree, filename="other.tar.gz"))
    elif defect == "tree-name":
        upstream["debian_tree"] = "other.tar.gz"
    elif defect == "tree-destination":
        tree["destination"] = "debian"
    elif defect == "tree-strip":
        tree["strip_components"] = 0
    elif defect == "tree-filtered":
        tree["targets"] = ["ubuntu"]
    elif defect == "other-repository":
        tree["url"] = tree["url"].replace("/elementary/hello-tuna/", "/someone/hello-tuna/")
    elif defect == "branch-packaging":
        tree["url"] = "https://github.com/elementary/hello-tuna/archive/deb-packaging.tar.gz"
    elif defect == "untagged-source":
        upstream_recipe["source"]["url"] = "https://github.com/elementary/hello-tuna/archive/main.tar.gz"
    with pytest.raises(SystemExit):
        tideforge.validate(upstream_recipe, "ubuntu")


@pytest.fixture
def in_tree_recipe(upstream_recipe):
    """touchegg's shape: the release tag itself carries debian/."""
    upstream_recipe["sources"] = []
    upstream_recipe["source"]["filename"] = "hello-tuna-1.2.3.tar.gz"
    upstream_recipe["outputs"]["deb"]["upstream_packaging"]["debian_tree"] = "hello-tuna-1.2.3.tar.gz"
    return upstream_recipe


def test_upstream_packaging_may_live_in_the_release_archive(in_tree_recipe):
    tideforge.validate(in_tree_recipe, "ubuntu")
    assert tideforge.upstream_deb_packaging(in_tree_recipe)["in_tree"] is True


def test_in_tree_upstream_packaging_takes_no_auxiliary_source(in_tree_recipe):
    in_tree_recipe["sources"] = [{
        "url": f"https://github.com/elementary/hello-tuna/archive/{'d' * 40}.tar.gz",
        "sha256": "b" * 64, "destination": ".",
    }]
    with pytest.raises(SystemExit):
        tideforge.validate(in_tree_recipe, "ubuntu")


def test_upstream_packaging_allows_non_deb_targets_and_rpm_only_sources(upstream_recipe):
    """A recipe with upstream_packaging for ubuntu can also target RPM distros."""
    upstream_recipe["targets"] = ["ubuntu", "opensuse-tumbleweed"]
    upstream_recipe["sources"].append({
        "url": "https://example.invalid/fix.patch",
        "sha256": "c" * 64,
        "filename": "fix.patch",
        "destination": "patches/fix.patch",
        "extract": False,
        "targets": ["opensuse-tumbleweed"],
    })
    tideforge.validate(upstream_recipe)
    assert "opensuse-tumbleweed" in upstream_recipe["targets"]
    spec = tideforge.render(upstream_recipe, "opensuse-tumbleweed")["hello-tuna.spec"]
    assert "Source2:" in spec and "fix.patch" in spec
    assert len(tideforge.source_entries(upstream_recipe, "ubuntu")) == 2


@pytest.fixture
def snapshot_recipe(upstream_recipe):
    """A main commit pinned because no tag builds on the target (mutter 50)."""
    commit = "e" * 40
    upstream_recipe["version"] = f"1.2.3+git20261128.{commit[:7]}"
    upstream_recipe["source"]["url"] = f"https://github.com/elementary/hello-tuna/archive/{commit}.tar.gz"
    upstream = upstream_recipe["outputs"]["deb"]["upstream_packaging"]
    upstream["format"] = "3.0 (quilt)"
    upstream["snapshot"] = {"base": "1.2.3", "commit": commit, "date": "20261128"}
    return upstream_recipe


def test_a_snapshot_sorts_above_its_base_and_below_the_next_tag(snapshot_recipe, tmp_path):
    tideforge.validate(snapshot_recipe, "ubuntu")
    changelog = tmp_path / "changelog"
    changelog.write_text(tideforge.render(snapshot_recipe, "ubuntu")["native-changelog"])
    version = subprocess.run(["dpkg-parsechangelog", "-l", str(changelog), "-S", "Version"],
                             capture_output=True, text=True, check=True).stdout.strip()
    assert version == "1.2.3+git20261128.eeeeeee-0tuna1"
    for lower, upper in [("1.2.3-0tuna1", version), (version, "1.2.4-0tuna1"),
                         (version, "1.2.4+tuna1")]:
        assert subprocess.run(["dpkg", "--compare-versions", lower, "lt", upper]).returncode == 0
    assert "eeeeeeee" in changelog.read_text()


def test_an_unreleased_base_sorts_below_its_release(snapshot_recipe, tmp_path):
    """session-settings: the packaging names 9.0.0, which upstream has not tagged."""
    snapshot = snapshot_recipe["outputs"]["deb"]["upstream_packaging"]["snapshot"]
    snapshot.update(base="2.0.0", unreleased=True)
    snapshot_recipe["version"] = "2.0.0~git20261128.eeeeeee"
    tideforge.validate(snapshot_recipe, "ubuntu")
    changelog = tmp_path / "changelog"
    changelog.write_text(tideforge.render(snapshot_recipe, "ubuntu")["native-changelog"])
    version = subprocess.run(["dpkg-parsechangelog", "-l", str(changelog), "-S", "Version"],
                             capture_output=True, text=True, check=True).stdout.strip()
    assert version == "2.0.0~git20261128.eeeeeee-0tuna1"
    for lower, upper in [("1.2.3-0tuna1", version), (version, "2.0.0-0tuna1")]:
        assert subprocess.run(["dpkg", "--compare-versions", lower, "lt", upper]).returncode == 0
    snapshot_recipe["version"] = "2.0.0+git20261128.eeeeeee"
    with pytest.raises(SystemExit):
        tideforge.validate(snapshot_recipe, "ubuntu")
    snapshot_recipe["version"] = "2.0.0~git20261128.eeeeeee"
    snapshot["unreleased"] = 1
    with pytest.raises(SystemExit):
        tideforge.validate(snapshot_recipe, "ubuntu")


@pytest.mark.parametrize("defect", [
    "short-commit", "bad-date", "extra-key", "version-mismatch", "tag-source", "other-commit",
])
def test_a_snapshot_refuses_anything_but_its_pinned_commit(snapshot_recipe, defect):
    snapshot = snapshot_recipe["outputs"]["deb"]["upstream_packaging"]["snapshot"]
    if defect == "short-commit":
        snapshot["commit"] = "e" * 12
    elif defect == "bad-date":
        snapshot["date"] = "2026-11-28"
    elif defect == "extra-key":
        snapshot["branch"] = "main"
    elif defect == "version-mismatch":
        snapshot_recipe["version"] = "1.2.3+git20261129.eeeeeee"
    elif defect == "tag-source":
        snapshot_recipe["source"]["url"] = \
            "https://github.com/elementary/hello-tuna/archive/refs/tags/1.2.3.tar.gz"
    elif defect == "other-commit":
        snapshot_recipe["source"]["url"] = \
            f"https://github.com/elementary/hello-tuna/archive/{'f' * 40}.tar.gz"
    with pytest.raises(SystemExit):
        tideforge.validate(snapshot_recipe, "ubuntu")


def test_recipe_renders_el10_rpm(recipe: dict) -> None:
    tideforge.validate(recipe, "el10")
    rendered = tideforge.render(recipe, "el10")
    spec = rendered["hello-tuna.spec"]
    assert "BuildRequires: meson" in spec
    assert "BuildRequires: gcc" in spec
    assert "%meson_install" in spec


def test_recipe_renders_ubuntu_debian_metadata(recipe: dict) -> None:
    rendered = tideforge.render(recipe, "ubuntu")
    assert "Build-Depends: debhelper-compat (= 13), meson, ninja-build" in rendered["debian/control"]
    # A single binary package stages straight into debian/hello-tuna, so no
    # .install file is rendered -- see
    # test_single_binary_package_renders_no_install_file.
    assert "debian/hello-tuna.install" not in rendered


def test_recipe_rejects_unknown_target(recipe: dict) -> None:
    recipe["targets"] = ["imaginary"]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_recipe_renders_subpackages(recipe: dict) -> None:
    recipe["outputs"] = {
        "rpm": {"subpackages": [{"name": "devel", "summary": "Headers", "files": ["usr/include/demo"]}]},
        "deb": {"packages": [{"name": "libdemo0", "files": ["usr/lib/libdemo.so.0"]}]},
    }
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")
    assert "%package devel" in rpm
    # A subpackage that declares no `requires` must not leak a Requires: line.
    devel_stanza = rpm.split("%package devel", 1)[1].split("%description devel", 1)[0]
    assert "Requires:" not in devel_stanza
    assert "Package: libdemo0" in deb["debian/control"]


def test_recipe_subpackage_requires_pulls_in_main_package(recipe: dict) -> None:
    # A -devel subpackage that ships only headers and the unversioned .so is
    # useless without the runtime library and daemons in the main package.
    # Declared `requires` must land inside the %package stanza (before its
    # %description) so `dnf install <name>-devel` resolves the full closure --
    # the libseat regression where installing libseat-devel alone left `seatd`
    # missing and the smoke test exited 127.
    recipe["outputs"] = {
        "rpm": {
            "subpackages": [
                {
                    "name": "devel",
                    "summary": "Headers",
                    "requires": ["%{name}%{?_isa} = %{version}-%{release}"],
                    "files": ["usr/include/demo"],
                }
            ]
        }
    }
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    devel_stanza = rpm.split("%package devel", 1)[1].split("%description devel", 1)[0]
    assert "Requires: %{name}%{?_isa} = %{version}-%{release}" in devel_stanza


def test_deb_split_development_half_declares_the_runtime_half(recipe: dict) -> None:
    # dpkg-shlibdeps derives nothing from the unversioned .so symlink a -dev
    # package ships, so without an explicit relation the rendered stanza carries
    # only ${shlibs:Depends}/${misc:Depends} and `apt-get install libdemo-dev`
    # leaves the library behind -- the xfconf split-package contract failure on
    # ubuntu and debian.
    recipe["outputs"] = {
        "deb": {
            "packages": [
                {"name": "libdemo0", "files": ["usr/lib/*/libdemo.so.0"]},
                {
                    "name": "libdemo-dev",
                    "depends": ["libdemo0 (= ${binary:Version})"],
                    "files": ["usr/include/demo", "usr/lib/*/libdemo.so"],
                },
            ]
        }
    }
    tideforge.validate(recipe, "ubuntu")
    control = tideforge.render(recipe, "ubuntu")["debian/control"]
    development_stanza = control.split("Package: libdemo-dev", 1)[1]
    assert "Depends: ${shlibs:Depends}, ${misc:Depends}, libdemo0 (= ${binary:Version})" in development_stanza


def test_deb_split_rejects_a_development_half_with_no_runtime_dependency(recipe: dict) -> None:
    recipe["outputs"] = {
        "deb": {
            "packages": [
                {"name": "libdemo0", "files": ["usr/lib/*/libdemo.so.0"]},
                {"name": "libdemo-dev", "files": ["usr/include/demo", "usr/lib/*/libdemo.so"]},
            ]
        }
    }
    with pytest.raises(SystemExit):
        tideforge.validate(recipe, "ubuntu")


def test_deb_single_package_shipping_headers_needs_no_sibling(recipe: dict) -> None:
    # libcli11-dev and friends are header-only single-package outputs: there is
    # no runtime half for them to depend on, so the split rule must not fire.
    recipe["outputs"] = {"deb": {"packages": [{"name": "libdemo-dev", "files": ["usr/include/demo"]}]}}
    tideforge.validate(recipe, "ubuntu")


def test_single_binary_package_renders_no_install_file(recipe: dict) -> None:
    # dh_auto_install stages into debian/tmp only when the source produces more
    # than one binary package; with a single one it installs straight into
    # debian/<that package>. A .install file then makes dh_install search
    # debian/tmp for files already in place and abort the build:
    #   dh_install: warning: Cannot find (any matches for) "usr/bin/ninja"
    #     (tried in ., debian/tmp)
    #   dh_install: error: missing files, aborting
    # ninja-build (cmake, one binary package) failed exactly this way on ubuntu
    # while building fine on el10.
    recipe["build_system"] = "cmake"
    assert "debian/hello-tuna.install" not in tideforge.render(recipe, "ubuntu")
    # Same for a single package the deb output renames, as cli11-devel does.
    recipe["outputs"] = {"deb": {"packages": [{"name": "libdemo-dev", "files": ["usr/include/demo"]}]}}
    assert "debian/libdemo-dev.install" not in tideforge.render(recipe, "ubuntu")


def test_split_deb_output_keeps_per_package_install_files(recipe: dict) -> None:
    # Two or more binary packages do stage through debian/tmp, so each keeps the
    # .install list that carves its share out of it.
    recipe["outputs"] = {
        "deb": {
            "packages": [
                {"name": "libdemo0", "files": ["usr/lib/*/libdemo.so.0"]},
                {
                    "name": "libdemo-dev",
                    "depends": ["libdemo0 (= ${binary:Version})"],
                    "files": ["usr/include/demo"],
                },
            ]
        }
    }
    rendered = tideforge.render(recipe, "ubuntu")
    assert rendered["debian/libdemo0.install"] == "usr/lib/*/libdemo.so.0\n"
    assert rendered["debian/libdemo-dev.install"] == "usr/include/demo\n"


def test_recipe_renders_arch_pkgbuild(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["targets"] = ["arch"]
    recipe["dependencies"]["build"]["targets"]["arch"] = ["pkgconf"]
    rendered = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "pkgname=hello-tuna" in rendered
    assert "cargo build --release --locked" in rendered
    assert "pkgconf" in rendered


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_prerelease_version_renders_native_form_per_format(recipe: dict) -> None:
    """One `~` prerelease version: RPM and Debian keep the tilde, pacman drops it."""
    recipe["version"] = "1.0.0~beta.1"
    recipe["build_system"] = "cargo"
    recipe["targets"] = ["el10", "debian", "arch"]
    tideforge.validate(recipe)
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "Version:        1.0.0~beta.1\n" in spec
    changelog = tideforge.render(recipe, "debian")["debian/changelog"]
    assert changelog.startswith("hello-tuna (1.0.0~beta.1-1) debian;")
    assert "\npkgver=1.0.0beta.1\n" in tideforge.render(recipe, "arch")["PKGBUILD"]


@pytest.mark.parametrize(
    ("older", "newer"),
    [("0.1.0", "1.0.0~beta.1"), ("1.0.0~beta.1", "1.0.0~beta.2"),
     ("1.0.0~beta.2", "1.0.0~rc.1"), ("1.0.0~rc.1", "1.0.0")],
)
def test_prerelease_versions_sort_identically_in_every_format(older: str, newer: str) -> None:
    """The upgrade path beta -> rc -> final holds under rpm, dpkg and alpm rules."""
    rpm = _load_script("rpm_vercmp")
    deb = _load_script("deb_version")
    alpm = _load_script("pacman_db")
    assert rpm.rpmvercmp(older, newer) == -1
    assert deb.compare(older, newer) == -1
    assert alpm.vercmp(tideforge.pacman_version(older), tideforge.pacman_version(newer)) == -1


@pytest.mark.parametrize("version", ["1.0.0-beta.1", "1.0~1", "1.0_1", "v1.0.0", "1:1.0", "1.0~beta~rc"])
def test_version_rejects_forms_some_format_cannot_carry(recipe: dict, version: str) -> None:
    recipe["version"] = version
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_recipe_renders_pinned_auxiliary_source_closure(recipe: dict) -> None:
    recipe["sources"] = [{
        "url": "https://example.com/vendor-1.0.tar.gz",
        "sha256": "b" * 64,
        "filename": "vendor.tar.gz",
        "destination": "third-party/vendor",
        "strip_components": 1,
    }]
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    # The `filename:` override differs from the URL basename (vendor-1.0.tar.gz),
    # so the provenance URL is dropped: rpmbuild would otherwise look for the URL
    # basename on disk and never find the file the fetch script wrote.
    assert "Source1:        vendor.tar.gz\n" in rpm
    assert "vendor-1.0.tar.gz" not in rpm
    assert "\\nSource" not in rpm
    assert "tar --extract --file %{SOURCE1} --strip-components=1 --directory third-party/vendor" in rpm
    assert "'vendor.tar.gz::https://example.com/vendor-1.0.tar.gz'" in arch
    assert "tar --extract --file \"$srcdir/vendor.tar.gz\" --strip-components=1 --directory third-party/vendor" in arch


def test_auxiliary_source_requires_safe_destination(recipe: dict) -> None:
    recipe["sources"] = [{"url": "https://example.com/vendor.tar.gz", "sha256": "b" * 64, "destination": "../vendor"}]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_dist_git_source_must_pin_a_commit(recipe: dict) -> None:
    base = "https://src.fedoraproject.org/rpms/cosmic-bg/raw/{ref}/f/vendor-config-1.4.0.toml"
    entry = {"sha256": "b" * 64, "destination": ".cargo/config.toml", "extract": False}
    # A branch tip stops resolving the moment Fedora rebases the package: the
    # per-version filename is replaced, and the recipe 404s at fetch time.
    recipe["sources"] = [{"url": base.format(ref="rawhide"), **entry}]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["sources"] = [{"url": base.format(ref="a" * 40), **entry}]
    tideforge.validate(recipe)


def test_recipe_renders_checksum_locked_auxiliary_file(recipe: dict) -> None:
    recipe["sources"] = [{
        "url": "https://example.com/vendor-config.toml",
        "sha256": "b" * 64,
        "filename": "vendor-config.toml",
        "destination": ".cargo/config.toml",
        "extract": False,
    }]
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    # The `filename:` override matches the URL basename here, so the provenance
    # URL is preserved and rpm still resolves %{SOURCE1} to the fetched file.
    assert "Source1:        vendor-config.toml::https://example.com/vendor-config.toml" in rpm
    assert "install -Dm0644 %{SOURCE1} .cargo/config.toml" in rpm
    assert 'install -Dm0644 "$srcdir/vendor-config.toml" .cargo/config.toml' in arch


def test_arch_pkgbuild_includes_runtime_dependencies(recipe: dict) -> None:
    recipe["targets"] = ["arch"]
    recipe["dependencies"]["runtime"] = {"targets": {"arch": ["glibc", "libinput>=1.0"]}}
    rendered = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "depends=('glibc' 'libinput>=1.0')" in rendered


def test_rpm_and_deb_preserve_runtime_dependencies(recipe: dict) -> None:
    recipe["dependencies"]["runtime"] = {"common": ["dbus"], "targets": {"el10": ["bluez"], "ubuntu": ["bluez"]}}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/control"]
    assert "Requires:       dbus" in rpm
    assert "Requires:       bluez" in rpm
    assert "Depends: ${shlibs:Depends}, ${misc:Depends}, dbus, bluez" in deb


def test_provides_renders_in_rpm_deb_and_arch(recipe: dict) -> None:
    """A declared `provides:` alias lands in every format (#169)."""
    recipe["provides"] = ["cosmic-icons"]
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/control"]
    assert "Provides:       cosmic-icons" in rpm
    assert "Provides: cosmic-icons" in deb
    recipe["targets"] = ["arch"]
    pkgbuild = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "provides=('cosmic-icons')" in pkgbuild


def test_arch_native_metadata_is_literal_and_format_scoped(recipe: dict, tmp_path) -> None:
    recipe["targets"].append("arch")
    recipe["files"]["common"].append("etc/pam.d/legacy-lock")
    recipe["outputs"] = {"arch": {
        "conflicts": ["legacy-desktop<2"], "replaces": ["legacy-desktop"],
        "backup": ["etc/pam.d/legacy-lock"],
    }}
    tideforge.validate(recipe, "arch")
    pkgbuild = tmp_path / "PKGBUILD"
    pkgbuild.write_text(tideforge.render(recipe, "arch")["PKGBUILD"])
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; declare -p conflicts replaces backup', "bash", str(pkgbuild)],
        capture_output=True, text=True, check=True,
    )
    assert 'declare -a conflicts=([0]="legacy-desktop<2")' in result.stdout
    assert 'declare -a replaces=([0]="legacy-desktop")' in result.stdout
    assert 'declare -a backup=([0]="etc/pam.d/legacy-lock")' in result.stdout
    assert "legacy-desktop" not in tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "legacy-desktop" not in tideforge.render(recipe, "ubuntu")["debian/control"]


@pytest.mark.parametrize("metadata", [
    None, [], {"backups": []}, {"backup": "etc/pam.d/legacy-lock"},
    {"backup": [None]}, {"backup": [""]},
    {"backup": ["etc/pam.d/legacy-lock", "etc/pam.d/legacy-lock"]},
    {"conflicts": ["legacy", "legacy"]}, {"replaces": "legacy"},
])
def test_arch_native_metadata_rejects_invalid_shape(recipe: dict, metadata) -> None:
    recipe["outputs"] = {"arch": metadata}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


@pytest.mark.parametrize("path", [
    "/etc/pam.d/legacy-lock", "../etc/pam.d/legacy-lock",
    "etc/../pam.d/legacy-lock", "etc//pam.d/legacy-lock",
    "./etc/pam.d/legacy-lock", "etc/pam.d/*", "etc/pam.d/[ab]",
    "etc/pam.d/legacy-lock\n", "etc/pam.d/legacy lock",
    "etc\\pam.d\\legacy-lock", "etc/pam.d/missing-lock",
])
def test_arch_backup_requires_safe_exact_shipped_file(recipe: dict, path: str) -> None:
    recipe["files"]["common"].append(path)
    if path == "etc/pam.d/missing-lock":
        recipe["files"]["common"].remove(path)
    recipe["outputs"] = {"arch": {"backup": [path]}}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_arch_install_script_retains_native_hook_execution(recipe, tmp_path, monkeypatch):
    script = tmp_path / "packages/hello-tuna/native.install"
    script.parent.mkdir(parents=True)
    script.write_text('post_install() { printf "%s" installed > "$1"; }\n')
    monkeypatch.setattr(tideforge, "ROOT", tmp_path)
    recipe["targets"].append("arch")
    recipe["outputs"] = {"arch": {
        "options": ["!lto"],
        "install_script": {"path": "packages/hello-tuna/native.install",
                           "sha256": hashlib.sha256(script.read_bytes()).hexdigest()},
    }}
    tideforge.validate(recipe, "arch")
    rendered = tideforge.render(recipe, "arch")
    build = tmp_path / "build"
    build.mkdir()
    for name, content in rendered.items():
        (build / name).write_text(content)
    receipt = tmp_path / "hook-receipt"
    subprocess.run(["bash", "-c",
                    'source PKGBUILD; source "$install"; post_install "$1"; '
                    'test "${options[0]}" = "!lto"',
                    "bash", str(receipt)], cwd=build, check=True)
    assert receipt.read_text() == "installed"
    assert (build / "hello-tuna.install").read_bytes() == script.read_bytes()


def test_sssd_native_pkgbuild_parses_without_losing_shell_quotes() -> None:
    recipe = tideforge.load_yaml(ROOT / "packages" / "sssd" / "package.yaml")
    rendered = tideforge.render(recipe, "arch")["PKGBUILD"]
    subprocess.run(["bash", "-n"], input=rendered, text=True, check=True)


@pytest.mark.parametrize("path", [
    "/tmp/foreign.install", "../foreign.install",
    "packages/other-package/foreign.install", "packages/hello-tuna/missing.install",
])
def test_arch_install_script_cannot_escape_its_recipe(recipe, tmp_path, monkeypatch, path):
    monkeypatch.setattr(tideforge, "ROOT", tmp_path)
    recipe["outputs"] = {"arch": {"install_script": {"path": path, "sha256": "a" * 64}}}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_arch_install_script_rejects_symlink_and_changed_payload(recipe, tmp_path, monkeypatch):
    owner = tmp_path / "packages/hello-tuna"
    owner.mkdir(parents=True)
    script = owner / "native.install"
    script.write_text("post_install() { :; }\n")
    monkeypatch.setattr(tideforge, "ROOT", tmp_path)
    recipe["outputs"] = {"arch": {"install_script": {
        "path": "packages/hello-tuna/native.install", "sha256": "a" * 64}}}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    expected = hashlib.sha256(script.read_bytes()).hexdigest()
    script.rename(owner / "target.install")
    script.symlink_to(owner / "target.install")
    recipe["outputs"]["arch"]["install_script"]["sha256"] = expected
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_recipe_without_provides_renders_no_provides_lines(recipe: dict) -> None:
    """Recipes without the key keep clean spec/control output."""
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/control"]
    assert "Provides:" not in rpm
    assert "Provides:" not in deb


@pytest.mark.parametrize(
    ("recipe_name", "target", "expected"),
    [
        ("kairpods", "el10", ["Requires:       dbus", "Requires:       bluez"]),
        ("dms-cli", "ubuntu", ["dms", "quickshell"]),
    ],
)
def test_real_recipes_keep_declared_runtime_metadata(
    recipe_name: str, target: str, expected: list[str]
) -> None:
    """Guard the concrete recipes that exposed the renderer regression (#117)."""
    recipe = tideforge.load_yaml(ROOT / "packages" / recipe_name / "package.yaml")
    tideforge.validate(recipe, target)
    rendered = tideforge.render(recipe, target)
    metadata = "\n".join(rendered.values())
    for dependency in expected:
        assert dependency in metadata


def tuna_desktop_rendered_runtime(target: str) -> set[str]:
    recipe = tideforge.load_yaml(ROOT / "packages/tuna-desktop/package.yaml")
    tideforge.validate(recipe, target)
    rendered = tideforge.render(recipe, target)
    if target == "arch":
        depends = next(
            line for line in rendered["PKGBUILD"].splitlines()
            if line.startswith("depends=(")
        )
        return set(depends.removeprefix("depends=(").removesuffix(")").replace("'", "").split())
    if target in {"ubuntu", "ubuntu-rolling", "debian", "trixie", "noble"}:
        depends = next(
            line for line in rendered["debian/control"].splitlines()
            if line.startswith("Depends:")
        )
        return {item.strip() for item in depends.removeprefix("Depends:").split(",")}
    if target == "gentoo":
        ebuild = next(value for name, value in rendered.items() if name.endswith(".ebuild"))
        return set(ebuild.split('RDEPEND="', 1)[1].split('"', 1)[0].split())
    spec = rendered["tuna-desktop.spec"].split("%description", 1)[0]
    return {
        line.removeprefix("Requires:").strip()
        for line in spec.splitlines() if line.startswith("Requires:")
    }


@pytest.mark.parametrize(
    "target",
    [
        "arch", "fedora", "rawhide", "eln", "el10", "ubuntu", "ubuntu-rolling",
        "debian", "trixie", "noble", "opensuse-tumbleweed", "gentoo",
    ],
)
def test_tuna_desktop_native_runtime_includes_colour_services(target: str) -> None:
    """D-Bus and spawned helpers cannot be inferred from ELF dependencies (#341)."""
    expected = {"colord", "gnome-color-manager"}
    if target == "gentoo":
        expected = {"x11-misc/colord", "gnome-extra/gnome-color-manager"}
    assert expected <= tuna_desktop_rendered_runtime(target)


@pytest.mark.parametrize(
    ("target", "module"),
    [
        # Arch's libcanberra carries the GTK3 module; it has no split package.
        ("arch", "libcanberra"),
        *((target, "libcanberra-gtk3") for target in ("fedora", "rawhide", "eln", "el10")),
        *(
            (target, "libcanberra-gtk3-module")
            for target in (
                "ubuntu", "ubuntu-rolling", "debian", "trixie", "noble",
                "opensuse-tumbleweed",
            )
        ),
        ("gentoo", "media-libs/libcanberra-gtk3"),
    ],
)
def test_tuna_desktop_native_runtime_includes_canberra_gtk3_module(
    target: str, module: str
) -> None:
    """GTK3 dlopen()s the module, so no ELF dependency names it (#1439)."""
    dependencies = tuna_desktop_rendered_runtime(target)
    assert module in dependencies
    if target == "arch":
        assert not any("canberra-gtk3" in name for name in dependencies)


def test_tuna_desktop_colour_runtime_contract_covers_every_factory_target() -> None:
    recipe = tideforge.load_yaml(ROOT / "packages/tuna-desktop/package.yaml")
    assert set(recipe["targets"]) == {
        "arch", "fedora", "rawhide", "eln", "el10", "ubuntu", "ubuntu-rolling",
        "debian", "trixie", "noble", "opensuse-tumbleweed", "gentoo",
    }


def test_dms_greeter_is_an_arch_recipe_with_runtime_closure() -> None:
    recipe = tideforge.load_yaml(ROOT / "packages" / "dms-greeter" / "package.yaml")
    tideforge.validate(recipe, "arch")
    pkgbuild = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "depends=('greetd' 'quickshell')" in pkgbuild
    assert "usr/bin/dms-greeter" in pkgbuild


def test_rpm_changelog_uses_a_valid_rpm_date(recipe: dict) -> None:
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "* Sat Jul 25 2026 TunaOS Package Factory" in spec


def test_go_rpm_disables_empty_automatic_debug_packages(recipe: dict) -> None:
    recipe["build_system"] = "go"
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert spec.startswith("%global debug_package %{nil}\nName:")


def test_data_rpm_disables_empty_automatic_debug_packages(recipe: dict) -> None:
    recipe["build_system"] = "data"
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert spec.startswith("%global debug_package %{nil}\nName:")


def test_cargo_rpm_retains_native_debug_packages(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert not spec.startswith("%global debug_package")


def test_custom_rpm_disables_empty_automatic_debug_packages(recipe: dict) -> None:
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": ["just build"]}
    recipe["install"] = {"commands": ["just rootdir={destdir} install"]}
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert spec.startswith("%global debug_package %{nil}\nName:")


def test_recipe_renders_go_builds(recipe: dict) -> None:
    recipe["build_system"] = "go"
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "debian")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "go build -buildmode=pie" in rpm
    assert "go build -buildmode=pie" in deb
    assert "go build -buildmode=pie" in arch
    assert "override_dh_dwz:\n\t:" in deb
    assert "debian/hello-tuna.install" not in tideforge.render(recipe, "debian")


def test_go_recipe_renders_prepare_tags_and_linker_flags(recipe: dict) -> None:
    recipe["build_system"] = "go"
    recipe["build"] = {
        "working_directory": "core",
        "go_package": "./cmd/demo",
        "binary": "demo",
        "prepare": ["make -C core sync-assets"],
        "go_tags": ["embedded", "wayland"],
        "go_ldflags": ["-s", "-w"],
        "go_module_mode": "vendor",
    }
    for target in ("el10", "debian", "arch"):
        rendered = "\n".join(tideforge.render(recipe, target).values())
        assert "make -C core sync-assets" in rendered
        assert "go build -buildmode=pie -trimpath -mod=vendor -tags embedded,wayland -ldflags '-s -w' -o demo ./cmd/demo" in rendered


def test_go_recipe_rejects_invalid_prepare_and_build_options(recipe: dict) -> None:
    recipe["build_system"] = "go"
    recipe["build"] = {"prepare": [""]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["build"] = {"go_tags": ["invalid tag"]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["build"] = {"go_ldflags": [1]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["build"] = {"go_module_mode": "mod"}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_recipe_installs_reviewed_source_files(recipe: dict) -> None:
    recipe["install"] = {"files": [{"source": "demo.service", "destination": "usr/lib/systemd/system/demo.service"}]}
    assert "install -Dm0644 demo.service %{buildroot}/usr/lib/systemd/system/demo.service" in tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "install -Dm0644 demo.service debian/hello-tuna/usr/lib/systemd/system/demo.service" in tideforge.render(recipe, "debian")["debian/rules"]
    assert "install -Dm0644 demo.service $pkgdir/usr/lib/systemd/system/demo.service" in tideforge.render(recipe, "arch")["PKGBUILD"]


def test_recipe_installs_reviewed_source_directories(recipe: dict) -> None:
    recipe["build_system"] = "data"
    recipe["install"] = {"directories": [{"source": "qml", "destination": "usr/share/demo"}]}
    assert "cp -a qml/. %{buildroot}/usr/share/demo/" in tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "cp -a qml/. $pkgdir/usr/share/demo/" in tideforge.render(recipe, "arch")["PKGBUILD"]


def test_recipe_installs_generated_files(recipe: dict) -> None:
    recipe["build_system"] = "data"
    recipe["install"] = {"generated_files": [{"destination": "usr/lib/pkgconfig/demo.pc", "content": "Name: demo\\n"}]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "printf '%s\\n' 'Name: demo\\n'" in rpm
    assert "debian/hello-tuna/usr/lib/pkgconfig/demo.pc" in deb
    assert "$pkgdir/usr/lib/pkgconfig/demo.pc" in arch


def test_generated_file_content_stays_on_one_shell_line(recipe: dict) -> None:
    # Every LINE of a debian/rules recipe is its own /bin/sh invocation, so a
    # quoted literal carrying real newlines reached the shell truncated:
    #   printf %s 'prefix=/usr
    #   /bin/sh: 1: Syntax error: Unterminated quoted string
    # That killed the wayland-protocols deb build while el10 (whose %install is
    # one shell script) rendered the same recipe fine.
    recipe["build_system"] = "data"
    recipe["install"] = {
        "generated_files": [
            {
                "destination": "usr/share/pkgconfig/demo.pc",
                "content": "prefix=/usr\ndatarootdir=${prefix}/share\n\nName: demo\n",
            }
        ]
    }
    for rendered in (tideforge.render(recipe, "el10")["hello-tuna.spec"], tideforge.render(recipe, "arch")["PKGBUILD"]):
        printf = next(line for line in rendered.splitlines() if "printf" in line)
        assert printf.endswith("demo.pc")
        assert printf.count("printf") == 1
    printf = next(line for line in tideforge.render(recipe, "ubuntu")["debian/rules"].splitlines() if "printf" in line)
    assert printf.endswith("demo.pc")
    # make expands $ before /bin/sh sees the recipe, so a pkg-config file's
    # ${prefix} reference has to reach the shell as $${prefix}.
    assert "$${prefix}" in printf
    assert "'${prefix}" not in printf


def test_custom_recipe_renders_native_install_contract(recipe: dict) -> None:
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": ["cargo build --release --offline"], "environment": {"RUSTFLAGS": "-C relocation-model=pic"}}
    recipe["install"] = {"commands": ["just rootdir={destdir} install"]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "debian")["debian/tideforge-install.sh"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "just rootdir=%{buildroot} install" in rpm
    assert "export RUSTFLAGS='-C relocation-model=pic'" in rpm
    assert "just rootdir=debian/hello-tuna install" in deb
    assert "just rootdir=$pkgdir install" in arch


def test_custom_deb_runs_each_step_as_one_shell(recipe: dict) -> None:
    """A custom deb build must keep its exports, cargo config and `$` intact.

    Inlined into debian/rules, every line ran in its own make shell: the
    environment exports were gone before the build command, cargo_config's
    multi-line printf split into unterminated quotes, and make expanded `$PWD`
    itself. tuna-desktop's first deb cells needed all three.
    """
    recipe["build_system"] = "custom"
    recipe["build"] = {
        "environment": {"TUNA_VERSION": "v1.0.0-beta.1"},
        "cargo_config": "[net]\noffline = true\n",
        "commands": ['export CARGO_HOME="$PWD/.cargo-home"', "cargo build --release"],
    }
    recipe["install"] = {"commands": ["install -Dm0755 target/release/x {destdir}/usr/bin/x"]}
    rendered = tideforge.render(recipe, "ubuntu")
    rules = rendered["debian/rules"]
    assert "override_dh_auto_build:\n\tsh debian/tideforge-build.sh\n" in rules
    assert "override_dh_auto_install:\n\tsh debian/tideforge-install.sh\n" in rules
    assert "TUNA_VERSION" not in rules
    script = rendered["debian/tideforge-build.sh"]
    assert script.startswith("set -e\n")
    assert script.index("export TUNA_VERSION=v1.0.0-beta.1") < script.index("cargo build --release")
    assert "printf %s '[net]\noffline = true\n' > .cargo/config.toml" in script
    assert 'export CARGO_HOME="$PWD/.cargo-home"' in script
    assert rendered["debian/tideforge-install.sh"] == "set -e\ninstall -Dm0755 target/release/x debian/hello-tuna/usr/bin/x\n"


def test_custom_recipe_requires_build_and_install_commands(recipe: dict) -> None:
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": []}
    recipe["install"] = {"commands": ["make install DESTDIR={destdir}"]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_deb_rooted_source_directory_excludes_generated_debian_metadata(recipe: dict) -> None:
    recipe["build_system"] = "data"
    recipe["source"]["directory"] = "."
    recipe["install"] = {"directories": [{"source": ".", "destination": "usr/share/demo"}]}
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert '[ "$$entry" = "./debian" ] && continue' in rules
    assert "debian/hello-tuna.install" not in tideforge.render(recipe, "ubuntu")


def test_rpm_rooted_release_archive_gets_a_safe_build_directory(recipe: dict) -> None:
    recipe["build_system"] = "data"
    recipe["source"]["directory"] = "."
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "%setup -q -c -n %{name}-%{version}" in spec
    assert "%autosetup -n ." not in spec


def test_go_recipe_uses_declared_module_and_binary(recipe: dict) -> None:
    recipe["build_system"] = "go"
    recipe["build"] = {"working_directory": "core", "go_package": "./cmd/demo", "binary": "demo"}
    assert "cd core\ngo build" in tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "core/demo" in tideforge.render(recipe, "arch")["PKGBUILD"]


def test_cargo_recipe_uses_declared_workspace_and_binary(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {"working_directory": "service", "cargo_package": "daemon", "binary": "demo-daemon"}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "debian")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "cd service\nCARGO_PROFILE_RELEASE_DEBUG=1 cargo build --release --locked --package daemon" in rpm
    assert "service/target/release/demo-daemon" in deb
    assert "cd service\n  CFLAGS+=(' -ffat-lto-objects')\n  CARGO_PROFILE_RELEASE_DEBUG=1 cargo build --release --locked --package daemon" in arch


def test_cargo_arch_emits_fat_lto_objects_for_c_shim_linking(recipe: dict) -> None:
    """Cargo PKGBUILDs must force fat LTO objects for C-compiling crates.

    Arch's makepkg enables LTO by default (OPTIONS=(... lto), LTOFLAGS=-flto=auto).
    A Rust crate that builds C via the cc crate -- niri's libspa-sys PipeWire
    bindings, for instance -- then emits pure thin-LTO bitcode whose wrapper
    symbols vanish at the final ld.lld link ("undefined symbol:
    spa_pod_object_find_prop_libspa_rs"). Emitting fat LTO objects keeps real
    machine code beside the bitcode so those symbols resolve, exactly as Arch's
    own niri PKGBUILD does. The flag is Arch-only and lives on its own line
    before the cargo invocation so it applies to the whole build.
    """
    recipe["build_system"] = "cargo"
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "CFLAGS+=(' -ffat-lto-objects')\n  CARGO_PROFILE_RELEASE_DEBUG=1 cargo build" in arch
    # The flag is specific to Arch's LTO-by-default toolchain; RPM and DEB paths
    # must not carry it.
    assert "-ffat-lto-objects" not in tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "-ffat-lto-objects" not in "\n".join(tideforge.render(recipe, "debian").values())


def test_cargo_recipe_renders_validated_build_environment(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {"environment": {"RUSTFLAGS": "-C link-arg=-lexample"}}
    for target in ("el10", "debian", "arch"):
        rendered = "\n".join(tideforge.render(recipe, target).values())
        assert "RUSTFLAGS='-C link-arg=-lexample' CARGO_PROFILE_RELEASE_DEBUG=1 cargo build" in rendered


def test_cargo_recipe_renders_locked_vendor_closure(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {
        "cargo_no_default_features": True,
        "cargo_features": ["udev", "smithay/renderer_gl"],
        "cargo_offline": True,
        "cargo_config": '[source.crates-io]\nreplace-with = "vendored-sources"\n',
    }
    for target in ("el10", "debian", "arch"):
        rendered = "\n".join(tideforge.render(recipe, target).values())
        assert "mkdir -p .cargo" in rendered
        assert "cargo build --release --locked --no-default-features --features udev,smithay/renderer_gl --offline" in rendered


def test_cargo_recipe_rejects_invalid_closure_configuration(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {"cargo_features": ["invalid feature"]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["build"] = {"cargo_offline": "yes"}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_build_environment_rejects_unsafe_names_and_non_string_values(recipe: dict) -> None:
    recipe["build"] = {"environment": {"bad-name": "value"}}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe["build"] = {"environment": {"RUSTFLAGS": 1}}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_cargo_recipe_can_explicitly_repair_a_root_lockfile_version(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {
        "cargo_locked": False,
        "cargo_lock_reason": "Upstream archive lockfile has an outdated root package version.",
    }
    for target in ("el10", "debian", "arch"):
        rendered = "\n".join(tideforge.render(recipe, target).values())
        assert "cargo build --release --locked" not in rendered
        assert "cargo build --release" in rendered


def test_unlocked_cargo_recipe_requires_an_explicit_reason(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["build"] = {"cargo_locked": False}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_cargo_recipe_can_install_session_assets(recipe: dict) -> None:
    recipe["build_system"] = "cargo"
    recipe["install"] = {"files": [{"source": "resources/demo.desktop", "destination": "usr/share/wayland-sessions/demo.desktop"}]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "debian")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "install -Dm0644 resources/demo.desktop %{buildroot}/usr/share/wayland-sessions/demo.desktop" in rpm
    assert "install -Dm0644 resources/demo.desktop debian/hello-tuna/usr/share/wayland-sessions/demo.desktop" in deb
    assert "install -Dm0644 resources/demo.desktop $pkgdir/usr/share/wayland-sessions/demo.desktop" in arch


def test_cmake_options_render_for_every_native_format(recipe: dict) -> None:
    recipe["build_system"] = "cmake"
    recipe["build"] = {"cmake_options": ["-DUSE_DEMO=OFF"]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "%cmake -DUSE_DEMO=OFF" in rpm
    assert "dh_auto_configure -- -DUSE_DEMO=OFF" in deb
    assert "cmake -B build -S . -DCMAKE_INSTALL_PREFIX=/usr -DUSE_DEMO=OFF" in arch


def test_meson_options_render_for_every_native_format(recipe: dict) -> None:
    recipe["build_system"] = "meson"
    recipe["build"] = {"meson_options": ["-Ddemo=enabled"]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "%meson -Ddemo=enabled" in rpm
    assert "dh_auto_configure -- -Ddemo=enabled" in deb
    assert "arch-meson build -Ddemo=enabled" in arch


def test_cmake_ninja_generator_renders_for_every_native_format(recipe: dict) -> None:
    recipe["build_system"] = "cmake"
    recipe["build"] = {"cmake_generator": "Ninja", "cmake_options": ["-DUSE_DEMO=OFF"]}
    rpm = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    deb = tideforge.render(recipe, "ubuntu")["debian/rules"]
    arch = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "%cmake -G Ninja -DUSE_DEMO=OFF" in rpm
    assert "cmake -B build -S . -DCMAKE_INSTALL_PREFIX=/usr -G Ninja -DUSE_DEMO=OFF" in arch
    # deb expresses the generator as the BUILDSYSTEM, not as a flag, and this
    # test used to assert the flag. That was the bug: debhelper's `cmake`
    # buildsystem runs make in dh_auto_build whatever -G says, so the flag
    # configured Ninja and then make ran against build.ninja --
    # "No targets specified and no makefile found" on every deb cell that asked
    # for Ninja (run 32556308211). cmake+ninja passes -GNinja itself and builds
    # with ninja, so passing -G by hand as well would put two -G flags on one
    # command line.
    assert "--buildsystem=cmake+ninja" in deb
    assert "dh_auto_configure -- -DUSE_DEMO=OFF" in deb
    assert "-G Ninja" not in deb


def test_dependency_capabilities_resolve_to_native_target_packages(recipe: dict) -> None:
    recipe["dependencies"]["build"] = {"capabilities": ["rust", "pkg-config"]}
    assert tideforge.target_dependencies(recipe, "el10") == ["rust", "cargo", "pkgconf-pkg-config"]
    assert tideforge.target_dependencies(recipe, "arch") == ["rust", "pkgconf"]


def test_unknown_dependency_capability_is_rejected(recipe: dict) -> None:
    recipe["dependencies"]["build"] = {"capabilities": ["imaginary-sdk"]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_deb_drops_redundant_debhelper_compat_from_recipe_dependencies(recipe: dict) -> None:
    """A bare debhelper-compat in a recipe must not reach debian/control.

    render_deb always emits "debhelper-compat (= 13)". When a recipe also listed
    a bare "debhelper-compat" the relation appeared twice, and dh read the
    unversioned one and aborted: "Could not parse desired debhelper compat level
    from relation: debhelper-compat". Broke xfconf on both debian and ubuntu.
    """
    recipe.setdefault("dependencies", {}).setdefault("build", {}).setdefault("targets", {})[
        "ubuntu"
    ] = ["debhelper-compat", "libglib2.0-dev"]
    control = tideforge.render(recipe, "ubuntu")["debian/control"]
    build_depends = next(
        line for line in control.splitlines() if line.startswith("Build-Depends:")
    )
    assert build_depends.count("debhelper-compat") == 1
    assert "debhelper-compat (= 13)" in build_depends
    assert "libglib2.0-dev" in build_depends


def test_native_deb_skips_upstream_test_suite(recipe: dict) -> None:
    """Native build systems must not auto-run the upstream test suite.

    debhelper's "dh $@" auto-runs dh_auto_test for meson/cmake/autotools builds.
    Those suites routinely need a session D-Bus, a machine-id, a display, or the
    network -- none of which exist in the minimal build container -- so xfconf's
    33 D-Bus integration tests aborted the build with "Cannot spawn a message bus
    without a machine-id". The RPM path emits no %check, so skip them here too for
    RPM/DEB parity.
    """
    for build_system in ("meson", "cmake", "autotools"):
        recipe["build_system"] = build_system
        rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
        assert "override_dh_auto_test:\n\t:\n" in rules


def test_custom_deb_does_not_emit_test_override(recipe: dict) -> None:
    """Non-native builds replace dh_auto_build/install and need no test override.

    The cargo/go/data/custom renderers do not hand debhelper a build system
    (custom pins --buildsystem=none), so dh_auto_test is already a no-op;
    emitting the override would be dead metadata.
    """
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": ["just build"]}
    recipe["install"] = {"commands": ["just rootdir={destdir} install"]}
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "override_dh_auto_test:" not in rules


def test_data_deb_disables_debhelper_build_system_autodetection(recipe: dict) -> None:
    """Data recipes must pin --buildsystem=none.

    Plain "dh $@" auto-detects a build system from whatever upstream ships.
    oversteer-udev installs only udev rules but upstream carries a meson.build,
    so debhelper ran dh_auto_configure under meson and failed with exit code 25
    — while the same recipe built fine as an RPM, which bypasses debhelper.
    """
    recipe["build_system"] = "data"
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "dh $@ --buildsystem=none" in rules


def test_custom_deb_disables_debhelper_build_system_autodetection(recipe: dict) -> None:
    """A custom recipe's scripts own the whole lifecycle.

    gtk4-layer-shell ships a meson.build, so plain "dh $@" ran
    dh_auto_configure on a second tree with upstream's default options, and
    dh_auto_test ran the placeholder test upstream registers whenever tests
    are disabled, which always fails.
    """
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": ["meson setup build", "meson compile -C build"]}
    recipe["install"] = {"commands": ["DESTDIR={destdir} meson install -C build"]}
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "\tdh $@ --buildsystem=none\n" in rules


def test_split_custom_deb_stages_in_debian_tmp_with_install_lists(recipe: dict) -> None:
    """Several binary packages from one custom install, as dh_auto_install does."""
    recipe["build_system"] = "custom"
    recipe["build"] = {"commands": ["meson setup build", "meson compile -C build"]}
    recipe["install"] = {
        "commands": ["DESTDIR={destdir} meson install -C build"],
        "files": [{"source": "LICENSE", "destination": "usr/share/licenses/hello-tuna/LICENSE"}],
    }
    recipe["outputs"] = {"deb": {"packages": [
        {"name": "libhello0", "files": ["usr/lib/*/libhello.so.*"]},
        {"name": "libhello-dev", "depends": ["libhello0 (= ${binary:Version})"],
         "files": ["usr/include/hello.h", "usr/lib/*/libhello.so"]},
    ]}}
    rendered = tideforge.render(recipe, "ubuntu")
    # Absolute, as %{buildroot}/$pkgdir are: meson resolves a relative
    # DESTDIR from its build directory.
    assert rendered["debian/tideforge-install.sh"] == 'set -e\nDESTDIR="$PWD"/debian/tmp meson install -C build\n'
    assert "LICENSE debian/tmp/usr/share/licenses/hello-tuna/LICENSE" in rendered["debian/rules"]
    assert rendered["debian/libhello0.install"] == "usr/lib/*/libhello.so.*\n"
    assert rendered["debian/libhello-dev.install"] == "usr/include/hello.h\nusr/lib/*/libhello.so\n"
    # A single-package custom recipe still installs straight into its package.
    del recipe["outputs"]
    single = tideforge.render(recipe, "ubuntu")
    assert "DESTDIR=debian/hello-tuna meson install" in single["debian/tideforge-install.sh"]
    assert not any(name.endswith(".install") for name in single)


def test_deb_render_emits_machine_readable_copyright(recipe: dict) -> None:
    # lintian: no-copyright-file was an error on every generated deb --
    # nothing emitted debian/copyright. dh_installdocs installs this one into
    # each binary package.
    rendered = tideforge.render(recipe, "ubuntu")
    copyright_file = rendered["debian/copyright"]
    assert "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/" in copyright_file
    assert "Upstream-Name: hello-tuna" in copyright_file
    assert "Source: https://example.com/hello-tuna-1.2.3.tar.gz" in copyright_file
    assert "License: Apache-2.0" in copyright_file


def test_autotools_deb_rules_delete_libtool_archives(recipe: dict) -> None:
    # Mirrors the rpm renderer's post-%make_install cleanup: shipped .la files
    # carry dependency_libs lintian rejects as a policy error
    # (non-empty-dependency_libs-in-la-file, libunwind-dev x5). Only libtool
    # emits them, so only the autotools rules carry the hook.
    recipe["build_system"] = "autotools"
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "execute_after_dh_auto_install:" in rules
    assert "find debian -name '*.la' -delete" in rules


def test_non_autotools_deb_rules_carry_no_libtool_cleanup(recipe: dict) -> None:
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "*.la" not in rules


def test_python_rpm_renders_pyproject_macros(recipe: dict) -> None:
    recipe["build_system"] = "python"
    recipe["dependencies"]["build"]["common"] = ["python3-devel", "python3-setuptools"]
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "%pyproject_wheel" in spec
    assert "%pyproject_install" in spec
    assert "BuildRequires: python3-devel" in spec


def test_python_rpm_disables_empty_debug_packages(recipe: dict) -> None:
    """Pure-Python packages produce no debuginfo; the build must not abort.

    C-extensions linked into a Python wheel can produce native debuginfo, but
    %pyproject_install does not generate the RPM debugsource payload the
    automatic debug package relies on.  Disable it the same way go/data/custom
    do so rpmbuild does not abort with "Empty %files file debugsourcefiles.list".
    """
    recipe["build_system"] = "python"
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert spec.startswith("%global debug_package %{nil}\nName:")


def test_python_deb_renders_pybuild(recipe: dict) -> None:
    recipe["build_system"] = "python"
    recipe["dependencies"]["build"]["targets"]["ubuntu"] = ["python3", "python3-setuptools", "dh-python"]
    rendered = tideforge.render(recipe, "ubuntu")
    rules = rendered["debian/rules"]
    control = rendered["debian/control"]
    assert "dh $@ --buildsystem=pybuild" in rules
    assert "Build-Depends: debhelper-compat (= 13), meson, python3, python3-setuptools, dh-python" in control
    # Native build system, so auto-test is skipped.
    assert "override_dh_auto_test:" in rules
    # Single binary package stages directly; no .install file.
    assert "debian/hello-tuna.install" not in rendered


def test_python_arch_renders_build_and_installer(recipe: dict) -> None:
    recipe["build_system"] = "python"
    recipe["targets"] = ["arch"]
    recipe["dependencies"]["build"]["targets"]["arch"] = ["python", "python-build", "python-installer", "python-setuptools"]
    pkgbuild = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "python -m build --wheel --no-isolation" in pkgbuild
    assert 'python -m installer --destdir="$pkgdir" dist/*.whl' in pkgbuild
    assert "python-build" in pkgbuild


def test_python_recipe_respects_prepare_commands(recipe: dict) -> None:
    recipe["build_system"] = "python"
    recipe["build"] = {"prepare": ["make generate-protos"]}
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "make generate-protos" in spec
    assert "make generate-protos\n%pyproject_wheel" in spec


def test_python_recipe_with_install_files_appends_to_staged_wheel(recipe: dict) -> None:
    recipe["build_system"] = "python"
    recipe["install"] = {"files": [{"source": "demo.service", "destination": "usr/lib/systemd/system/demo.service"}]}
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "install -Dm0644 demo.service %{buildroot}/usr/lib/systemd/system/demo.service" in spec
    rules = tideforge.render(recipe, "ubuntu")["debian/rules"]
    assert "install -Dm0644 demo.service debian/hello-tuna/usr/lib/systemd/system/demo.service" in rules
    pkgbuild = tideforge.render(recipe, "arch")["PKGBUILD"]
    assert "install -Dm0644 demo.service $pkgdir/usr/lib/systemd/system/demo.service" in pkgbuild


@pytest.mark.parametrize("defect", ["other-recipe", "digest", "extra-key", "not-a-list"])
def test_upstream_packaging_patches_are_recipe_owned_and_locked(
    upstream_recipe, tmp_path, monkeypatch, defect
):
    patch = tmp_path / "packages/hello-tuna/patches/0001.patch"
    patch.parent.mkdir(parents=True)
    patch.write_text("--- a/debian/control\n+++ b/debian/control\n")
    manifest = tmp_path / "manifests/package-factory.yaml"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes((ROOT / "manifests/package-factory.yaml").read_bytes())
    monkeypatch.setattr(tideforge, "ROOT", tmp_path)
    entry = {"path": "packages/hello-tuna/patches/0001.patch",
             "sha256": hashlib.sha256(patch.read_bytes()).hexdigest()}
    upstream = upstream_recipe["outputs"]["deb"]["upstream_packaging"]
    upstream["patches"] = [entry]
    tideforge.validate(upstream_recipe, "ubuntu")
    if defect == "other-recipe":
        entry["path"] = "packages/other/patches/0001.patch"
    elif defect == "digest":
        entry["sha256"] = "0" * 64
    elif defect == "extra-key":
        entry["strip"] = 1
    elif defect == "not-a-list":
        upstream["patches"] = entry
    with pytest.raises(SystemExit):
        tideforge.validate(upstream_recipe, "ubuntu")


def test_wingpanel_rpm_devel_lists_only_installed_files():
    """An unmatched %files path fails rpmbuild, and an unlisted one does too."""
    # libwingpanel's development files from `meson install` of the pinned
    # snapshot on Tumbleweed. Upstream versions every name with the API (9).
    installed = {
        "usr/include/wingpanel-9/wingpanel-9.h",
        "usr/lib64/libwingpanel-9.so",
        "usr/lib64/pkgconfig/wingpanel-9.pc",
        "usr/share/vala/vapi/wingpanel-9.deps",
        "usr/share/vala/vapi/wingpanel-9.vapi",
    }
    recipe = tideforge.load_yaml(ROOT / "packages/io.elementary.wingpanel/package.yaml")
    spec = tideforge.render(recipe, "opensuse-tumbleweed")["io.elementary.wingpanel.spec"]
    stanza = spec.split("%files devel\n", 1)[1].split("\n\n", 1)[0]
    listed = [line.lstrip("/") for line in stanza.splitlines()]
    owned = {
        path: {entry for entry in listed if path == entry or path.startswith(f"{entry}/")}
        for path in installed
    }
    assert all(owned.values()), "installed development files the subpackage omits"
    assert set(listed) == set().union(*owned.values()), "listed files upstream does not install"


@pytest.mark.parametrize(
    "indicator",
    [
        "bluetooth", "datetime", "keyboard", "network",
        "nightlight", "notifications", "power", "sound",
    ],
)
def test_wingpanel_indicator_rpm_ships_its_plugin(indicator):
    """Wingpanel loads each indicator from the indicatorsdir in wingpanel-9.pc."""
    name = f"io.elementary.panel.{indicator}"
    recipe = tideforge.load_yaml(ROOT / f"packages/{name}/package.yaml")
    # sid takes the keyboard indicator from its own recipe (#1645).
    sid = [] if indicator == "keyboard" else ["debian"]
    assert recipe["targets"] == ["ubuntu", "ubuntu-rolling", "opensuse-tumbleweed", *sid]
    spec = tideforge.render(recipe, "opensuse-tumbleweed")[f"{name}.spec"]
    assert "BuildRequires: pkgconfig(wingpanel-9)" in spec.splitlines()
    listed = spec.split("%files\n", 1)[1].split("\n\n", 1)[0].splitlines()
    plugin = f"/usr/lib64/wingpanel-9/lib{indicator}.so"
    assert plugin in listed
    assert not [path for path in listed if path.startswith("/usr/share/doc/")]
    assert plugin in recipe["verify"]["targets"]["opensuse-tumbleweed"]["smoke"]


def rpm_requires(preamble: str) -> set[str]:
    return set(re.findall(r"^Requires:\s*(.+?)\s*$", preamble, re.MULTILINE))


@pytest.mark.parametrize(
    ("name", "build_requires", "requires", "main_file"),
    [
        (
            "io.elementary.quick-settings",
            ["pkgconfig(wingpanel-9)", "pkgconfig(packagekit-glib2)"],
            {
                "accountsservice", "gnome-settings-daemon", "gsettings-desktop-schemas",
                "pantheon-settings-daemon",
            },
            "/usr/lib64/wingpanel-9/libquick-settings.so",
        ),
        (
            "io.elementary.applications-menu",
            ["pkgconfig(wingpanel-9)", "pkgconfig(switchboard-3)"],
            {"bc", "zeitgeist"},
            "/usr/lib64/wingpanel-9/libslingshot.so",
        ),
        (
            "io.elementary.greeter",
            ["pkgconfig(liblightdm-gobject-1)", "desktop-file-utils"],
            {
                "accountsservice", "gala", "gnome-settings-daemon", "gsettings-desktop-schemas",
                "lightdm", "pantheon-initial-setup", "pantheon-settings-daemon",
            },
            "/usr/share/xgreeters/io.elementary.greeter.desktop",
        ),
        (
            "pantheon-files",
            ["pkgconfig(granite)", "pkgconfig(libgit2-glib-1.0)"],
            {"gsettings-desktop-schemas", "gvfs", "pkexec", "tumbler", "zeitgeist"},
            "/usr/bin/io.elementary.files",
        ),
        (
            "io.elementary.dock",
            ["pkgconfig(gnome-desktop-4)", "pkgconfig(gtk4-wayland)"],
            {"gala >= 9.0.0"},
            "/usr/bin/io.elementary.dock",
        ),
        (
            "io.elementary.settings-daemon",
            ["pkgconfig(gexiv2)", "pkgconfig(packagekit-glib2)"],
            {
                "accountsservice", "gala >= 9.0.0", "gnome-settings-daemon",
                "gsettings-desktop-schemas",
            },
            "/usr/bin/io.elementary.settings-daemon",
        ),
        (
            "io.elementary.portals",
            ["accountsservice-vala", "pkgconfig(pantheon-wayland-1)"],
            {"accountsservice", "gala >= 9.0.0", "gsettings-desktop-schemas"},
            "/usr/libexec/xdg-desktop-portal-pantheon",
        ),
        (
            "io.elementary.session-settings",
            ["pkgconfig(gnome-settings-daemon)", "pkgconfig(systemd)"],
            {
                "gala >= 9.0.0", "gnome-session", "gnome-settings-daemon",
                "io.elementary.wingpanel",
            },
            "/usr/share/wayland-sessions/pantheon-wayland.desktop",
        ),
    ],
)
def test_pantheon_app_rpm_ships_its_main_file(name, build_requires, requires, main_file):
    recipe = tideforge.load_yaml(ROOT / f"packages/{name}/package.yaml")
    assert set(recipe["targets"]) - {"ubuntu-rolling", "trixie", "debian"} == {"ubuntu", "opensuse-tumbleweed"}
    spec = tideforge.render(recipe, "opensuse-tumbleweed")[f"{name}.spec"]
    lines = spec.splitlines()
    for requirement in build_requires:
        assert f"BuildRequires: {requirement}" in lines
    # rpm finds libraries itself; schemas, D-Bus services and executed programs
    # are only in the package if the recipe names them.
    assert rpm_requires(spec.split("%description\n", 1)[0]) == requires
    listed = spec.split("%files\n", 1)[1].split("\n\n", 1)[0].splitlines()
    assert main_file in listed
    smoke = recipe["verify"]["targets"]["opensuse-tumbleweed"]["smoke"]
    assert main_file in smoke
    # The verify container has only the package and what it requires.
    commands = {command.split()[0] for command in smoke.split("&&")}
    assert commands == {"test"}, "the smoke test runs a tool nothing installs"


@pytest.mark.parametrize(
    ("name", "distribution_name"),
    [
        ("io.elementary.dock", "pantheon-dock"),
        ("io.elementary.settings-daemon", "pantheon-settings-daemon"),
        ("io.elementary.portals", "xdg-desktop-portal-pantheon"),
    ],
)
def test_gala_9_rpm_replaces_the_tumbleweed_package(name, distribution_name):
    """Tumbleweed's builds call gala 8's D-Bus names and own the same files (#1462)."""
    recipe = tideforge.load_yaml(ROOT / f"packages/{name}/package.yaml")
    spec = tideforge.render(recipe, "opensuse-tumbleweed")[f"{name}.spec"]
    relations = re.findall(
        r"^(Provides|Obsoletes|Conflicts): +(.+)$", spec.split("%description\n", 1)[0], re.MULTILINE
    )
    evr = "%{version}-%{release}"
    assert relations == [
        # Other packages require the distribution name.
        ("Provides", f"{distribution_name} = {evr}"),
        ("Obsoletes", f"{distribution_name} < {evr}"),
        # The translations are in our main package, so -lang overlaps too.
        ("Obsoletes", f"{distribution_name}-lang < {evr}"),
        # A later distribution build is not obsoleted, but still overlaps.
        ("Conflicts", distribution_name),
        ("Conflicts", f"{distribution_name}-lang"),
    ]


def test_rpm_relations_are_validated_and_leave_other_specs_alone(recipe, capsys):
    spec = tideforge.render(recipe, "el10")["hello-tuna.spec"]
    assert "Obsoletes:" not in spec and "Conflicts:" not in spec
    for bad in ("roost", [""], ["roost\nRequires: other"], [1], ["roost", "roost"]):
        recipe["outputs"] = {"rpm": {"obsoletes": bad}}
        with pytest.raises(SystemExit):
            tideforge.validate(recipe)
        assert "outputs.rpm.obsoletes" in capsys.readouterr().err


def test_pantheon_session_rpm_ships_the_whole_session():
    """Without the .session file or the drop-in, the login entry starts nothing."""
    name = "io.elementary.session-settings"
    recipe = tideforge.load_yaml(ROOT / f"packages/{name}/package.yaml")
    spec = tideforge.render(recipe, "opensuse-tumbleweed")[f"{name}.spec"]
    # `meson install` of 9.1.0 against gnome-settings-daemon 49 or later.
    session = {
        "/usr/lib/systemd/user/gnome-session@pantheon-wayland.target.d/session.conf",
        "/usr/share/gnome-session/sessions/pantheon-wayland.session",
        "/usr/share/wayland-sessions/pantheon-wayland.desktop",
    }
    listed = spec.split("%files\n", 1)[1].split("\n\n", 1)[0].splitlines()
    assert set(listed) == session | {"/usr/share/applications/pantheon-mimeapps.list"}
    # Upstream's default falls back to a session only Ubuntu has.
    assert "-Dfallback-session=gnome" in spec
    smoke = recipe["verify"]["targets"]["opensuse-tumbleweed"]["smoke"]
    assert {command.split()[-1] for command in smoke.split("&&")} == session


def test_pantheon_files_rpm_splits_every_installed_file():
    """An unpackaged file fails rpmbuild: #1433 left out the installed .vapi."""
    # `meson install` of the pinned 7.3.3 on Tumbleweed, one entry per path or
    # per directory the recipe lists whole.
    runtime = {
        "/usr/bin/io.elementary.files",
        "/usr/bin/io.elementary.files-daemon",
        "/usr/bin/io.elementary.files-pkexec",
        "/usr/lib/systemd/user/io.elementary.files.xdg-desktop-portal.service",
        "/usr/lib64/io.elementary.files",
        "/usr/lib64/libpantheon-files-core.so.*",
        "/usr/libexec/io.elementary.files.xdg-desktop-portal",
        "/usr/share/applications/io.elementary.files.desktop",
        "/usr/share/dbus-1/services/io.elementary.files.Filemanager1.service",
        "/usr/share/dbus-1/services/io.elementary.files.service",
        "/usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.elementary.files.service",
        "/usr/share/glib-2.0/schemas/io.elementary.files.gschema.xml",
        "/usr/share/locale/*/LC_MESSAGES/io.elementary.files.mo",
        "/usr/share/metainfo/io.elementary.files.metainfo.xml",
        "/usr/share/polkit-1/actions/io.elementary.files.policy",
        "/usr/share/xdg-desktop-portal/portals/io.elementary.files.portal",
    }
    development = {
        "/usr/include/pantheon-files-core",
        "/usr/lib64/libpantheon-files-core.so",
        "/usr/lib64/pkgconfig/pantheon-files-core.pc",
        "/usr/share/vala/vapi/pantheon-files-core.vapi",
    }
    recipe = tideforge.load_yaml(ROOT / "packages/pantheon-files/package.yaml")
    spec = tideforge.render(recipe, "opensuse-tumbleweed")["pantheon-files.spec"]

    def listed(stanza: str) -> set[str]:
        return set(spec.split(f"{stanza}\n", 1)[1].split("\n\n", 1)[0].splitlines())

    assert listed("%files") == runtime
    assert listed("%files devel") == development
    # The header and vapi use these; the generated .pc does not name them.
    preamble = spec.split("%package devel\n", 1)[1].split("%description devel\n", 1)[0]
    assert rpm_requires(preamble) == {
        "%{name}%{?_isa} = %{version}-%{release}",
        "pkgconfig(gee-0.8)",
        "pkgconfig(granite)",
        "pkgconfig(gtk+-3.0)",
    }
    # The verify cell installs -devel, so it has to look at both halves.
    verify = recipe["verify"]["targets"]["opensuse-tumbleweed"]
    assert verify["install_name"] == "pantheon-files-devel"
    assert "/usr/lib64/pkgconfig/pantheon-files-core.pc" in verify["smoke"]
    assert "/usr/share/vala/vapi/pantheon-files-core.vapi" in verify["smoke"]


def _gala(name):
    return yaml.safe_load((ROOT / "packages" / name / "package.yaml").read_text())


def test_trixie_gala_builds_the_upstream_line_that_matches_its_mutter():
    """trixie has mutter 48 and granite 7.6.0 (#1645).

    gala 9 needs mutter 50. gala 8.6.0 and later need granite 7.7 (Granite.Box).
    """
    recipe = _gala("gala-trixie")
    assert (recipe["version"], recipe["targets"]) == ("8.5.1", ["trixie"])
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    # debian/control and its changelog name the source gala, not the recipe.
    assert changelog.startswith("gala (8.5.1+tuna1) trixie; ")
    assert tideforge.verify_metadata(recipe, "trixie")["install_name"] == "gala"


def test_the_gala_9_targets_are_unchanged_by_the_trixie_recipe():
    recipe = _gala("gala")
    assert recipe["version"] == "9.0.0"
    assert "trixie" not in recipe["targets"]
    assert {"ubuntu", "opensuse-tumbleweed"} <= set(recipe["targets"])
    changelog = tideforge.render(recipe, "ubuntu")["native-changelog"]
    assert changelog.startswith(f"gala (9.0.0+{recipe['release']}) resolute; ")


def test_trixie_keeps_the_pantheon_wayland_that_matches_its_gala():
    """pantheon-wayland 9 depends on gala >= 9.0.0; trixie has gala 8 (#1662)."""
    path = ROOT / "packages/pantheon-wayland-1-trixie/package.yaml"
    recipe = _gala("pantheon-wayland-1-trixie")
    assert (recipe["version"], recipe["targets"]) == ("1.1.0", ["trixie"])
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    assert changelog.startswith("pantheon-wayland-1 (1.1.0+tuna1) trixie; ")
    assert tideforge.cell_peer_recipes(path, "trixie") == [ROOT / "packages/gala-trixie/package.yaml"]
    assert "trixie" not in _gala("pantheon-wayland-1")["targets"]


@pytest.mark.parametrize("name, version, binary, packaging", [
    # 9.0.0 is the GTK 4 port to gala 9's D-Bus names.
    ("io.elementary.wingpanel-trixie", "8.0.4", "io.elementary.wingpanel", "bbb9ac0db21e"),
    # 8.3.0 and later need granite 7.7.
    ("io.elementary.dock-trixie", "8.2.0", "io.elementary.dock", "02ee6c5271c8"),
    # 9.1.0 requires io.elementary.gala.service, which gala 8 does not install.
    ("io.elementary.session-settings-trixie", "9.0.0",
     "io.elementary.session-settings", "f97d9dbc460d"),
    # 9.x needs GTK 4.20; trixie has 4.18.
    ("io.elementary.settings-daemon-trixie", "8.5.0",
     "io.elementary.settings-daemon", "3d5fc2b07520"),
    # 8.2.0 and later use Granite.Box, added in granite 7.7.
    ("io.elementary.portals-trixie", "8.1.0", "io.elementary.portals", "96d363b9a6f7"),
])
def test_pantheon_shell_and_session_build_for_trixie_against_gala_8(
    name, version, binary, packaging,
):
    """trixie has mutter 48, granite 7.6.0 and gala 8 (#1645).

    Their gala and pantheon-wayland siblings are published, so no peers.
    """
    recipe = _gala(name)
    assert (recipe["name"], recipe["version"]) == (name, version)
    assert recipe["targets"] == ["trixie"]
    assert "ci" not in recipe
    assert f"-deb-packaging-{packaging}.tar.gz" in (
        recipe["outputs"]["deb"]["upstream_packaging"]["debian_tree"])
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    assert changelog.startswith(f"{binary} ({version}+{recipe['release']}) trixie; ")


@pytest.mark.parametrize("name, build_depends", [
    # meson.build asks for systemd.pc, which nothing in trixie's closure pulls.
    ("io.elementary.portals-trixie", ["systemd-dev"]),
    # trixie has no libgdk-pixbuf2.0-dev.
    ("io.elementary.settings-daemon-trixie", ["libgdk-pixbuf-2.0-dev", "systemd-dev"]),
])
def test_trixie_pantheon_build_depends_exist_on_trixie(name, build_depends):
    text = _trixie_packaging_patch(_gala(name), "debian/control")
    for package in build_depends:
        assert f"\n+               {package},\n" in text
    assert "\n+               libgdk-pixbuf2.0-dev,\n" not in text


def test_trixie_session_keeps_the_gnome_settings_daemon_autostart_files():
    """trixie has gnome-settings-daemon 48.

    meson builds /etc/xdg/autostart files below 49, and upstream's 9.0.0
    install file dropped etc.
    """
    recipe = _gala("io.elementary.session-settings-trixie")
    install = _trixie_packaging_patch(
        recipe, "debian/io.elementary.session-settings.install")
    assert "\n+etc\n" in install


def test_trixie_session_provides_pantheon_xsession_settings_on_gala_8():
    """grouper installs the old name; upstream depends on elementary-meta."""
    recipe = _gala("io.elementary.session-settings-trixie")
    control = _trixie_packaging_patch(recipe, "debian/control")
    depends = [line for line in control.splitlines() if line.startswith("+Depends:")]
    assert depends == [
        "+Depends: gnome-session-bin, gala (>= 8.5.1), gala (<< 9.0.0), "
        "xwayland, ${misc:Depends}"
    ]
    assert tideforge.verify_metadata(recipe, "trixie")["install_name"] == (
        "pantheon-xsession-settings")


@pytest.mark.parametrize("name, version, binary", [
    ("io.elementary.initial-setup", "8.0.1", "io.elementary.initial-setup"),
    # Every terminal 8.x needs granite 7.7; 7.2.0 is the last GTK 3 release.
    ("io.elementary.terminal-trixie", "7.2.0", "io.elementary.terminal"),
    # 8.0.2 and later need granite 7.7.
    ("pantheon-agent-polkit-trixie", "8.0.1", "pantheon-agent-polkit"),
    # 8.1.1 and later use Granite.CssClass, added in granite 7.7.
    ("io.elementary.notifications-trixie", "8.1.0", "io.elementary.notifications"),
])
def test_pantheon_apps_without_a_gala_line_build_for_trixie(name, version, binary):
    """trixie has granite 7.6.0 (#1645)."""
    recipe = _gala(name)
    assert (recipe["name"], recipe["version"]) == (name, version)
    # initial-setup shares one recipe with sid; the others are -trixie lines.
    assert ("debian" in recipe["targets"]) == (name == "io.elementary.initial-setup")
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    assert changelog.startswith(f"{binary} ({version}+{recipe['release']}) trixie; ")
    assert tideforge.verify_metadata(recipe, "trixie")["install_name"] == binary


def test_trixie_terminal_build_depends_on_xauth_for_its_xvfb_tests():
    """7.2.0 runs its tests under xvfb-run, which fails without xauth.

    trixie's xvfb only recommends xauth, and the cell's build-dep skips
    recommends; upstream's Build-Depends names xvfb alone.
    """
    recipe = _gala("io.elementary.terminal-trixie")
    tideforge.validate(recipe, "trixie")
    text = _trixie_packaging_patch(recipe, "debian/control")
    assert "\n+               xauth,\n" in text


@pytest.mark.parametrize("name, version, binary, source, packaging", [
    # 8.1.2 is the last GTK 3 greeter; it builds against mutter 48.
    ("io.elementary.greeter-trixie", "8.1.2", "io.elementary.greeter",
     "io.elementary.greeter", "a888f7d643e3"),
    # 8.0.0 needs granite 7.7; trixie still has libchamplain-0.12 for 6.3.3.
    ("io.elementary.tasks-trixie", "6.3.3", "io.elementary.tasks",
     "io.elementary.tasks", "05936aa1df5e"),
    # 9.0.0 needs granite 7.7 and GTK 4.20; trixie still has libchamplain-0.12.
    ("maya-calendar-trixie", "8.0.2", "maya-calendar", "maya-calendar", "fbafda0db8a8"),
])
def test_pantheon_greeter_tasks_and_calendar_build_for_trixie(
    name, version, binary, source, packaging,
):
    """The rest of grouper's apt list that trixie lacks (#1645)."""
    recipe = _gala(name)
    assert (recipe["name"], recipe["version"]) == (name, version)
    assert recipe["targets"] == ["trixie"]
    assert recipe["source"]["url"].endswith(f"/archive/refs/tags/{version}.tar.gz")
    upstream = recipe["outputs"]["deb"]["upstream_packaging"]
    assert upstream["suite"] == "trixie"
    assert f"-deb-packaging-{packaging}.tar.gz" in upstream["debian_tree"]
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    assert changelog.startswith(f"{source} ({version}+{recipe['release']}) trixie; ")
    assert tideforge.verify_metadata(recipe, "trixie")["install_name"] == binary


def test_trixie_greeter_depends_on_what_8_1_2_opens_and_spawns():
    """The compositor opens gala's io.elementary.desktop.background schema, and
    the session manager spawns gsd-* helpers. Upstream's Depends names neither,
    and settings-daemon pulls neither in.
    """
    control = _trixie_packaging_patch(_gala("io.elementary.greeter-trixie"), "debian/control")
    assert "\n+         gala,\n" in control
    assert "\n+         gnome-settings-daemon,\n" in control
    assert "\n+               patch,\n" in control


def test_trixie_greeter_builds_its_settings_daemon_as_a_peer():
    path = ROOT / "packages/io.elementary.greeter-trixie/package.yaml"
    assert tideforge.cell_peer_recipes(path, "trixie") == [
        ROOT / "packages/io.elementary.settings-daemon-trixie/package.yaml"]


def test_trixie_greeter_adds_one_card_per_user(tmp_path):
    """8.1.2 reloads every user on each user_added signal (#1598).

    The packaging carries the guard into the tree and debian/rules applies it,
    once, however often the same tree is built.
    """
    recipe = _gala("io.elementary.greeter-trixie")
    carrier = _trixie_packaging_patch(recipe, "debian/rules")
    name = "0001-skip-users-that-already-have-a-card.patch"
    guard = (ROOT / "packages/io.elementary.greeter-trixie/patches" / name).read_text()
    added = carrier.split(f"+++ b/debian/tuna-patches/{name}\n", 1)[1]
    assert "".join(line[1:] for line in added.splitlines(True)[1:]) == guard
    assert "if (has_card (lightdm_user)) {" in guard
    rules = [line for line in carrier.splitlines() if name in line and line.startswith("+\t")]
    assert len(rules) == 2


def _trixie_packaging_patch(recipe, target):
    """The checksummed packaging patch of the recipe that changes `target`."""
    found = []
    for entry in recipe["outputs"]["deb"]["upstream_packaging"]["patches"]:
        content = (ROOT / entry["path"]).read_bytes()
        assert hashlib.sha256(content).hexdigest() == entry["sha256"]
        if f"+++ b/{target}\n" in content.decode():
            found.append(content.decode())
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize("call, fixed", [
    ("application.run (null)", True),
    ("application.run (args)", False),
])
def test_trixie_terminal_tests_run_the_application_with_an_argv0(tmp_path, call, fixed):
    """7.2.0's tests pass an empty argument array, which the app reads past.

    local_command_line starts at args[1], so the Application test segfaults.
    debian/rules gives both calls an argv[0], and stops the build if the
    calls are not there to be replaced.
    """
    recipe = _gala("io.elementary.terminal-trixie")
    patch = _trixie_packaging_patch(recipe, "debian/rules")
    # The part of upstream's debian/rules that the patch touches.
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "rules").write_text(
        "%:\n\tdh $@ --buildsystem=meson\n\n"
        "override_dh_strip:\n"
        "\tdh_strip --dbgsym-migration='pantheon-terminal-dbg (<< 0.4.3)'\n\n"
        "override_dh_missing:\n\tdh_missing --fail-missing\n"
    )
    subprocess.run(["patch", "-p1", "-s"], input=patch, text=True, cwd=tmp_path, check=True)
    source = tmp_path / "src" / "tests" / "Application.vala"
    source.parent.mkdir(parents=True)
    source.write_text(f"        if ({call} != 0) {{\n" * 2)
    make = ["make", "-f", "debian/rules", "execute_before_dh_auto_configure"]
    runs = [subprocess.run(make, cwd=tmp_path, capture_output=True) for _ in range(2)]
    # A second build of the same tree must behave as the first did.
    assert [run.returncode == 0 for run in runs] == [fixed, fixed]
    if fixed:
        line = '        if (application.run ({ "io.elementary.terminal" }) != 0) {\n'
        assert source.read_text() == line * 2


def test_trixie_dock_finds_a_window_without_find_custom(tmp_path):
    """dock 8.2.0 passes a uint64 uid to find_custom as a pointer.

    GCC 14 rejects that, so debian/rules replaces the call with upstream's
    later loop before configure.
    """
    recipe = _gala("io.elementary.dock-trixie")
    patch = _trixie_packaging_patch(recipe, "debian/rules")
    (tmp_path / "debian").mkdir()
    (tmp_path / "debian" / "rules").write_text("#!/usr/bin/make -f\n\n%:\n\tdh $@\n\n")
    subprocess.run(["patch", "-p1", "-s"], input=patch, text=True, cwd=tmp_path, check=True)
    source = tmp_path / "src" / "WindowSystem" / "WindowSystem.vala"
    source.parent.mkdir(parents=True)
    # 8.2.0's find_window, between its neighbours.
    source.write_text(
        "    }\n"
        "\n"
        "    public Window? find_window (uint64 uid) {\n"
        "        uint index;\n"
        "        if (windows.find_custom (uid, (win, uid) => {\n"
        "            return win.uid == (uint64) uid;\n"
        "        }, out index)) {\n"
        "            return windows[index];\n"
        "        }\n"
        "\n"
        "        return null;\n"
        "    }\n"
        "\n"
        "    private async void sync_windows () requires (desktop_integration != null) {\n"
    )
    make = ["make", "-f", "debian/rules", "execute_before_dh_auto_configure"]
    # A second build of the same tree must behave as the first did.
    for _ in range(2):
        subprocess.run(make, cwd=tmp_path, capture_output=True, check=True)
    text = source.read_text()
    assert "find_custom" not in text
    assert (
        "        foreach (var window in windows) {\n"
        "            if (window.uid == uid) {\n"
        "                return window;\n"
        "            }\n"
        "        }\n"
        "\n"
        "        return null;\n"
    ) in text


@pytest.mark.parametrize("multiarch", ["x86_64-linux-gnu", "aarch64-linux-gnu"])
def test_trixie_portals_checks_accept_the_multiarch_libexecdir(tmp_path, multiarch):
    """Its packaging is debhelper compat 9, so libexecdir is lib/<multiarch>."""
    recipe = _gala("io.elementary.portals-trixie")
    installed = [
        f"/usr/lib/{multiarch}/xdg-desktop-portal-pantheon",
        "/usr/share/xdg-desktop-portal/portals/pantheon.portal",
    ]
    assert {f"/{path}" for path in recipe["files"]["common"]} <= set(installed)
    # Stand in for dpkg on the built package.
    for command, output in (("dpkg", "\n".join(installed)), ("dpkg-query", "8.1.0+tuna1")):
        stub = tmp_path / command
        stub.write_text(f"#!/bin/sh\ncat <<'END'\n{output}\nEND\n")
        stub.chmod(0o755)
    smoke = tideforge.verify_metadata(recipe, "trixie")["smoke"]
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    assert subprocess.run(["sh", "-c", smoke], env=env).returncode == 0


@pytest.mark.parametrize("name", [
    "io.elementary.initial-setup", "pantheon-agent-polkit-trixie",
])
def test_trixie_pantheon_wayland_users_build_it_and_its_gala_first(name):
    path = ROOT / "packages" / name / "package.yaml"
    assert tideforge.cell_peer_recipes(path, "trixie") == [
        ROOT / "packages" / peer / "package.yaml"
        for peer in ("gala-trixie", "pantheon-wayland-1-trixie")
    ]


@pytest.mark.parametrize("listed, accepted", [
    (["base", "middle"], True),
    (["middle", "base"], False),
    (["middle"], False),
])
def test_a_peer_with_peers_needs_all_of_them_listed_before_it(tmp_path, listed, accepted):
    for name, peers in (("base", []), ("middle", ["base"]), ("top", listed)):
        path = tmp_path / name / "package.yaml"
        path.parent.mkdir()
        path.write_text(yaml.safe_dump(
            {"name": name, "targets": ["trixie"], "ci": {"peers": peers}}
        ))
    top = tmp_path / "top" / "package.yaml"
    if accepted:
        assert [p.parent.name for p in tideforge.cell_peer_recipes(top, "trixie")] == listed
    else:
        with pytest.raises(SystemExit):
            tideforge.cell_peer_recipes(top, "trixie")


@pytest.mark.parametrize("peers", [{"noble": ["gala-trixie"]}, {"trixie": "gala-trixie"}])
def test_per_target_peers_are_validated(peers):
    recipe = _gala("pantheon-wayland-1-trixie")
    recipe["ci"] = {"peers": peers}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


@pytest.mark.parametrize("source_name", ["", "../gala", "gala\nevil", 1])
def test_upstream_packaging_source_name_is_validated(upstream_recipe, source_name):
    upstream_recipe["outputs"]["deb"]["upstream_packaging"]["source"] = source_name
    with pytest.raises(SystemExit):
        tideforge.validate(upstream_recipe)


@pytest.mark.parametrize("source_name", [None, "hello-upstream"])
def test_assembly_names_the_upstream_source_package(upstream_recipe, tmp_path, source_name):
    """A second recipe for one upstream source cannot share its recipe name."""
    deb_source = source_name or upstream_recipe["name"]
    archives = {
        "primary": {"hello-tuna-1.2.3/meson.build": ""},
        "packaging": {
            "top/debian/control": f"Source: {deb_source}\nMaintainer: A <a@b.c>\n",
            "top/debian/source/format": "3.0 (quilt)\n",
            "top/debian/changelog": f"{deb_source} (1.2.3) noble; urgency=medium\n",
        },
    }
    cache = tmp_path / ".cache/tideforge/sources"
    cache.mkdir(parents=True)
    digests = {}
    for label, files in archives.items():
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            for name, text in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(text.encode())
                tar.addfile(info, io.BytesIO(text.encode()))
        digests[label] = hashlib.sha256(buffer.getvalue()).hexdigest()
        (cache / digests[label]).write_bytes(buffer.getvalue())
    upstream_recipe["source"]["sha256"] = digests["primary"]
    upstream_recipe["sources"][0]["sha256"] = digests["packaging"]
    upstream = upstream_recipe["outputs"]["deb"]["upstream_packaging"]
    upstream["format"] = "3.0 (quilt)"
    if source_name:
        upstream["source"] = source_name
    recipe_path = tmp_path / "package.yaml"
    recipe_path.write_text(yaml.safe_dump(upstream_recipe))
    root = tmp_path / "work"
    for name, text in tideforge.render(upstream_recipe, "ubuntu").items():
        (root / "rendered" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "rendered" / name).write_text(text)
    result = subprocess.run(
        [sys.executable, "scripts/assemble-deb-source-tree.py", str(recipe_path), str(root), "ubuntu"],
        cwd=ROOT, env={**os.environ, "HOME": str(tmp_path)}, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    changelog = root / "source/hello-tuna-1.2.3/debian/changelog"
    assert changelog.read_text().startswith(f"{deb_source} (1.2.3-0tuna1) resolute; ")
    assert (root / f"source/{deb_source}_1.2.3.orig.tar.gz").is_file()


@pytest.mark.parametrize("renamed_to, accepted", [("hello-new", True), ("hello-other", False)])
def test_assembly_accepts_a_source_package_the_recipe_patch_renames(
    upstream_recipe, tmp_path, renamed_to, accepted
):
    """Upstream renamed the project; its older packaging still says the old name (#1645)."""
    control = "Source: hello-old\nMaintainer: A <a@b.c>\n"
    archives = {
        "primary": {"hello-tuna-1.2.3/meson.build": ""},
        "packaging": {
            "top/debian/control": control,
            "top/debian/source/format": "3.0 (native)\n",
            "top/debian/changelog": "hello-old (1.2.3) noble; urgency=medium\n",
        },
    }
    cache = tmp_path / ".cache/tideforge/sources"
    cache.mkdir(parents=True)
    digests = {}
    for label, files in archives.items():
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            for name, text in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(text.encode())
                tar.addfile(info, io.BytesIO(text.encode()))
        digests[label] = hashlib.sha256(buffer.getvalue()).hexdigest()
        (cache / digests[label]).write_bytes(buffer.getvalue())
    upstream_recipe["source"]["sha256"] = digests["primary"]
    upstream_recipe["sources"][0]["sha256"] = digests["packaging"]
    # The patch must live in the recipe's directory, so assemble from a copy.
    repo = tmp_path / "repo"
    for directory in ("scripts", "manifests"):
        shutil.copytree(ROOT / directory, repo / directory)
    relative = f"packages/{upstream_recipe['name']}/patches/rename.patch"
    patch = repo / relative
    patch.parent.mkdir(parents=True)
    patch.write_text(
        "--- a/debian/control\n+++ b/debian/control\n@@ -1,2 +1,2 @@\n"
        f"-Source: hello-old\n+Source: {renamed_to}\n Maintainer: A <a@b.c>\n"
    )
    upstream = upstream_recipe["outputs"]["deb"]["upstream_packaging"]
    upstream["source"] = "hello-new"
    upstream["patches"] = [
        {"path": relative, "sha256": hashlib.sha256(patch.read_bytes()).hexdigest()}
    ]
    recipe_path = patch.parents[1] / "package.yaml"
    recipe_path.write_text(yaml.safe_dump(upstream_recipe))
    root = tmp_path / "work"
    (root / "rendered").mkdir(parents=True)
    (root / "rendered/native-changelog").write_text(
        "hello-new (1.2.3+tuna1) resolute; urgency=medium\n"
    )
    result = subprocess.run(
        [sys.executable, "scripts/assemble-deb-source-tree.py", str(recipe_path), str(root), "ubuntu"],
        cwd=repo, env={**os.environ, "HOME": str(tmp_path)}, capture_output=True, text=True,
    )
    if not accepted:
        assert result.returncode != 0
        assert "recipe expects 'hello-new'" in result.stderr
        return
    assert result.returncode == 0, result.stderr
    debian = root / "source/hello-tuna-1.2.3/debian"
    assert (debian / "control").read_text().startswith("Source: hello-new\n")
    assert (debian / "changelog").read_text().startswith("hello-new (1.2.3+tuna1) ")


# The wingpanel content: each is the newest release that builds against
# libwingpanel-8. The next one, or upstream's main, needs wingpanel-9.
TRIXIE_WINGPANEL_CONTENT = [
    ("io.elementary.applications-menu", "8.0.4", "184a5be81900"),
    ("io.elementary.quick-settings", "1.4.0", "70832be32f46"),
    # The next packaging commit drops libnotify-dev, which 8.0.0 still needs.
    ("io.elementary.panel.bluetooth", "8.0.0", "529232b17c93"),
    ("io.elementary.panel.datetime", "2.4.2", "d3ba5958868c"),
    ("io.elementary.panel.keyboard", "2.4.2", "b94260ef3927"),
    ("io.elementary.panel.network", "8.0.1", "a2529e903108"),
    ("io.elementary.panel.nightlight", "2.1.3", "a45bac6797b5"),
    ("io.elementary.panel.notifications", "7.1.1", "e8c491ea084c"),
    ("io.elementary.panel.power", "8.0.2", "0579b279b966"),
    ("io.elementary.panel.sound", "8.0.3", "3530d68bdf2c"),
]


@pytest.mark.parametrize("binary, version, packaging", TRIXIE_WINGPANEL_CONTENT)
def test_pantheon_wingpanel_content_builds_for_trixie(binary, version, packaging):
    """trixie's published wingpanel is 8.0.4, libwingpanel-8 (#1645)."""
    name = f"{binary}-trixie"
    recipe = _gala(name)
    assert (recipe["name"], recipe["version"]) == (name, version)
    assert recipe["targets"] == ["trixie"]
    upstream = recipe["outputs"]["deb"]["upstream_packaging"]
    assert f"-deb-packaging-{packaging}.tar.gz" in upstream["debian_tree"]
    tideforge.validate(recipe, "trixie")
    changelog = tideforge.render(recipe, "trixie")["native-changelog"]
    # The notifications packaging at this commit is quilt, the others native.
    quilt = binary == "io.elementary.panel.notifications"
    assert upstream["format"] == ("3.0 (quilt)" if quilt else "3.0 (native)")
    built = f"{version}{'-0' if quilt else '+'}{recipe['release']}"
    assert changelog.startswith(f"{binary} ({built}) trixie; ")
    assert f"= {built}" in recipe["verify"]["smoke"]
    assert tideforge.verify_metadata(recipe, "trixie")["install_name"] == binary
    assert "trixie" not in _gala(binary)["targets"]
    assert "libwingpanel-9" not in str(recipe)


@pytest.mark.parametrize(
    "binary", [b for b, _, _ in TRIXIE_WINGPANEL_CONTENT if b != "io.elementary.quick-settings"])
def test_trixie_wingpanel_content_uses_the_names_grouper_installs(binary):
    """These releases' packaging says slingshot-launcher and wingpanel-indicator-*."""
    control = _trixie_packaging_patch(_gala(f"{binary}-trixie"), "debian/control")
    added = [line for line in control.splitlines() if line.startswith(("+Source:", "+Package:"))]
    assert added == [f"+Source: {binary}", f"+Package: {binary}"]


@pytest.mark.parametrize("indicator", ["datetime", "network", "power"])
def test_trixie_indicator_rules_do_not_strip_the_old_package_name(indicator):
    """dh_strip -p fails on a package debian/control no longer has."""
    rules = _trixie_packaging_patch(
        _gala(f"io.elementary.panel.{indicator}-trixie"), "debian/rules")
    assert f"\n-\tdh_strip -p wingpanel-indicator-{indicator} " in rules
    assert "\n+\tdh_strip" not in rules


def test_trixie_notifications_indicator_depends_on_the_schema_it_opens():
    """7.1.1 opens io.elementary.notifications unguarded; GLib aborts wingpanel."""
    control = _trixie_packaging_patch(
        _gala("io.elementary.panel.notifications-trixie"), "debian/control")
    assert "\n+Depends: io.elementary.notifications, " in control
    assert "\n+               libgdk-pixbuf-2.0-dev,\n" in control


def test_trixie_quick_settings_depends_on_the_schemas_it_opens():
    """1.4.0 opens org.gnome.settings-daemon schemas unguarded; GLib aborts wingpanel.

    io.elementary.settings-daemon does not pull their owner in.
    """
    control = _trixie_packaging_patch(
        _gala("io.elementary.quick-settings-trixie"), "debian/control")
    assert "\n+    gnome-settings-daemon-common,\n" in control


def test_trixie_applications_menu_builds_its_switchboard_library_as_a_peer():
    """Debian has no libswitchboard-3-dev."""
    path = ROOT / "packages/io.elementary.applications-menu-trixie/package.yaml"
    assert tideforge.cell_peer_recipes(path, "trixie") == [
        ROOT / "packages/io.elementary.settings/package.yaml"]
