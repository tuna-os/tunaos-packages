"""A custom recipe's one-target steps reach that target and no other (#836).

tuna-desktop builds a private gtk4-layer-shell on trixie only. The source,
the build step and the install step are scoped by target; a leak would put a
second gtk4-layer-shell into every other target's package.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("tideforge", ROOT / "scripts" / "tideforge.py")
tideforge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tideforge)

TUNA = yaml.safe_load((ROOT / "packages" / "tuna-desktop" / "package.yaml").read_text(encoding="utf-8"))


def test_trixie_renders_the_private_library_and_sid_does_not():
    trixie = tideforge.render_deb(TUNA, "trixie")
    sid = tideforge.render_deb(TUNA, "debian")
    build, install = trixie["debian/tideforge-build.sh"], trixie["debian/tideforge-install.sh"]
    assert "meson setup .gtk4-layer-shell-build private/gtk4-layer-shell" in build
    # The private build runs before cargo, so pkg-config already sees it.
    assert build.index("PKG_CONFIG_PATH") < build.index("cargo build")
    assert install.index("cp -a share/tuna-desktop/icons") < install.index("patchelf --set-rpath")
    assert "libgtk4-layer-shell-dev" not in trixie["debian/control"]
    for rendered in (sid["debian/tideforge-build.sh"], sid["debian/tideforge-install.sh"]):
        assert "gtk4-layer-shell" not in rendered
        assert "patchelf" not in rendered


def test_other_formats_never_see_the_trixie_source():
    spec = tideforge.render_rpm(TUNA, "fedora")["tuna-desktop.spec"]
    pkgbuild = tideforge.render_pkgbuild(TUNA, "arch")["PKGBUILD"]
    assert "gtk4-layer-shell-1.3.0.tar.gz" not in spec
    assert "gtk4-layer-shell-1.3.0.tar.gz" not in pkgbuild
    assert "patchelf" not in spec and "patchelf" not in pkgbuild


def test_a_step_for_a_target_the_recipe_does_not_enable_is_rejected():
    # alma10 is a factory target tuna-desktop does not enable.
    recipe = copy.deepcopy(TUNA)
    recipe["build"]["targets"]["alma10"] = recipe["build"]["targets"].pop("trixie")
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)
    recipe = copy.deepcopy(TUNA)
    recipe["sources"][1]["targets"] = ["alma10"]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_noble_uses_the_versioned_toolchain_and_the_factory_layer_shell():
    noble = tideforge.render_deb(TUNA, "noble")
    control, build = noble["debian/control"], noble["debian/tideforge-build.sh"]
    build_depends = next(line for line in control.splitlines() if line.startswith("Build-Depends:"))
    for name in ("rustc-1.97", "cargo-1.97", "libgtk4-layer-shell-dev (>= 1.2)", "libgtk-4-dev (>= 4.14)"):
        assert name in build_depends
    # Noble's unversioned rustc/cargo are 1.75: never ask for them.
    assert not {"rustc", "cargo"} & {item.strip().split(" ")[0] for item in build_depends.split(":", 1)[1].split(",")}
    assert build.index('export PATH="/usr/lib/rust-1.97/bin:$PATH"') < build.index("cargo build")
    assert "libgtk4-layer-shell0 (>= 1.2)" in control
    # No private copy: noble has no system gtk4-layer-shell to shadow.
    for rendered in (build, noble["debian/tideforge-install.sh"]):
        assert "gtk4-layer-shell-build" not in rendered and "patchelf" not in rendered
    assert noble["debian/changelog"].startswith("tuna-desktop (1.0.0~beta.5-3) noble;")


def test_ubuntu_noble_publishes_and_verifies_tuna_desktop():
    plan = json.loads(subprocess.run(
        [sys.executable, "scripts/plan-deb-publish.py", "--packages", "tuna-desktop", "--distros", "ubuntu-noble"],
        capture_output=True, text=True, cwd=ROOT, check=True,
    ).stdout)
    assert {row["target"] for row in plan["matrix"]["include"]} == {"noble"}
    assert {row["install"] for row in plan["verify_matrix"]["include"]} == {"tuna-desktop"}


def _tar(name: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    return buffer.getvalue()


@pytest.mark.parametrize(("target", "present"), [("trixie", True), ("debian", False)])
def test_deb_assembly_unpacks_a_scoped_source_only_for_its_target(tmp_path, target, present):
    primary, extra = _tar("hello-1/main.c"), _tar("lib-1/lib.c")
    cache = tmp_path / "home" / ".cache" / "tideforge" / "sources"
    cache.mkdir(parents=True)
    for payload in (primary, extra):
        (cache / hashlib.sha256(payload).hexdigest()).write_bytes(payload)
    recipe = tmp_path / "recipe.yaml"
    recipe.write_text(yaml.safe_dump({
        "name": "hello",
        "version": "1",
        "source": {"url": "https://example.com/p.tar.gz", "sha256": hashlib.sha256(primary).hexdigest(), "directory": "hello-1"},
        "sources": [{"url": "https://example.com/l.tar.gz", "sha256": hashlib.sha256(extra).hexdigest(),
                     "destination": "private/lib", "targets": ["trixie"]}],
    }))
    root = tmp_path / "root"
    (root / "rendered" / "debian").mkdir(parents=True)
    (root / "rendered" / "debian" / "rules").write_text("#!/usr/bin/make -f\n")
    env = dict(os.environ, HOME=str(tmp_path / "home"))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "assemble-deb-source-tree.py"), str(recipe), str(root), target],
        capture_output=True, text=True, env=env, cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    assert (root / "source" / "hello-1" / "private" / "lib" / "lib.c").is_file() is present


def test_debian_trixie_publishes_and_verifies_its_install_name():
    plan = json.loads(subprocess.run(
        [sys.executable, "scripts/plan-deb-publish.py", "--packages", "tuna-desktop", "--distros", "debian-trixie"],
        capture_output=True, text=True, cwd=ROOT, check=True,
    ).stdout)
    assert {row["target"] for row in plan["matrix"]["include"]} == {"trixie"}
    assert {row["install"] for row in plan["verify_matrix"]["include"]} == {"tuna-desktop"}
    ubuntu = json.loads(subprocess.run(
        [sys.executable, "scripts/plan-deb-publish.py", "--packages", "cpptrace-devel", "--distros", "ubuntu"],
        capture_output=True, text=True, cwd=ROOT, check=True,
    ).stdout)
    assert {row["install"] for row in ubuntu["verify_matrix"]["include"]} == {"libcpptrace-dev"}


# Runa needs Rust 1.99 (runa/Cargo.toml rust-version); only these targets meet it (#1699).
RUNA_TARGETS = {"arch", "fedora", "rawhide", "eln", "el10", "debian", "opensuse-tumbleweed", "gentoo"}


@pytest.mark.parametrize("target", TUNA["targets"])
def test_runa_is_built_and_shipped_only_where_rust_meets_its_floor(target):
    rendered = "\n".join(tideforge.render_for_target(TUNA, target).values())
    smoke = tideforge.verify_metadata(TUNA, target)["smoke"]
    build_depends = " ".join(TUNA["dependencies"]["build"]["targets"][target])
    if target in RUNA_TARGETS:
        assert "(cd runa && cargo build --release --locked --offline" in rendered
        assert "runa/.cargo/config.toml" in rendered
        # Fat LTO got rustc SIGKILLed (out of memory) on the canary builders.
        assert rendered.index("CARGO_PROFILE_RELEASE_LTO=off") < rendered.index("(cd runa && cargo build")
        assert any(i.get("filename") == "tuna-desktop-runa-vendor.tar.gz"
                   for i in tideforge.source_entries(TUNA, target))
        for binary in ("runa-tuna", "tuna-settings"):
            assert f"/usr/bin/{binary}" in rendered
            assert "/usr/bin/$b" in smoke or binary in smoke
        assert "for b in runa-tuna tuna-settings" in smoke
        if target == "gentoo":
            # The ebuild states the floor once, as RUST_MIN_VER (build.rust_version), not in an atom.
            assert 'RUST_MIN_VER="1.99"' in rendered
        else:
            assert "1.99" in build_depends
        # The offline build never runs upstream's fetching script.
        assert "runa/setup" not in rendered
    else:
        for text in (rendered, smoke):
            assert "runa" not in text
        assert "1.99" not in build_depends
        assert all(i.get("filename") != "tuna-desktop-runa-vendor.tar.gz"
                   for i in tideforge.source_entries(TUNA, target))
    # The GTK shell is built the same way everywhere.
    assert "-p tuna-shell-gtk" in rendered


@pytest.mark.parametrize("target", sorted(RUNA_TARGETS))
def test_the_runa_smoke_is_valid_shell_and_needs_v4l_utils(target):
    smoke = tideforge.verify_metadata(TUNA, target)["smoke"]
    subprocess.run(["bash", "-n"], input=smoke, text=True, check=True)
    runtime = " ".join(TUNA["dependencies"]["runtime"]["targets"][target])
    v4l = "libv4l" if target == "gentoo" else "v4l-utils"
    assert v4l in runtime and "vulkan" in runtime


def test_files_targets_cannot_name_a_target_the_recipe_does_not_enable():
    recipe = copy.deepcopy(TUNA)
    recipe["files"]["targets"]["alma10"] = ["usr/bin/runa-tuna"]
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def test_smoke_append_extends_the_common_smoke_and_cannot_replace_it():
    recipe = copy.deepcopy(TUNA)
    recipe["verify"]["targets"]["rawhide"]["smoke"] = "true"
    with pytest.raises(SystemExit):
        tideforge.validate_verify(recipe)
    common = TUNA["verify"]["smoke"]
    assert tideforge.verify_metadata(TUNA, "rawhide")["smoke"].startswith(common)
    assert tideforge.verify_metadata(TUNA, "ubuntu")["smoke"] == common
