"""Tests for the modular Tideforge compiler boundaries, model, backends, and syntax policy."""
from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from tideforge_compiler import (  # noqa: E402
    BACKENDS,
    NormalizedRecipe,
    ShellSyntax,
    TargetSpec,
    environment_exports,
    install_commands,
    install_directories,
    render_for_target,
    validate_common,
)
from tideforge_compiler.backends import (  # noqa: E402
    DEB_BACKEND,
    EBUILD_BACKEND,
    PKGBUILD_BACKEND,
    RPM_BACKEND,
)


def _sample_recipe() -> dict:
    return {
        "schema": 1,
        "name": "hello-tuna",
        "version": "1.2.3",
        "release": 1,
        "summary": "Hello Tuna",
        "description": "A test package.",
        "license": "Apache-2.0",
        "source": {
            "url": "https://example.com/hello-tuna-1.2.3.tar.gz",
            "sha256": "a" * 64,
        },
        "build_system": "meson",
        "dependencies": {
            "build": {
                "common": ["meson"],
                "targets": {"el10": ["gcc"], "ubuntu": ["ninja-build"]},
            }
        },
        "files": {"common": ["usr/bin/hello-tuna"]},
        "targets": ["el10", "ubuntu", "arch"],
    }


def test_normalized_recipe_is_immutable_and_target_merge_does_not_mutate_input() -> None:
    raw = _sample_recipe()
    raw["build"] = {
        "environment": {"CFLAGS": "-O2"},
        "environment_by_target": {"el10": {"EXTRA_FLAG": "1"}},
    }
    model = NormalizedRecipe.from_mapping(raw)
    with pytest.raises(dataclasses.FrozenInstanceError):
        model.name = "mutated"  # type: ignore[misc]

    el10_model = model.for_target("el10")
    ubuntu_model = model.for_target("ubuntu")
    assert el10_model.build.environment == {"CFLAGS": "-O2", "EXTRA_FLAG": "1"}
    assert ubuntu_model.build.environment == {"CFLAGS": "-O2"}
    assert "EXTRA_FLAG" not in raw["build"]["environment"]
    assert "environment_by_target" in raw["build"]


def test_backends_are_registered_and_render_independently() -> None:
    assert set(BACKENDS) == {"rpm", "deb", "pkg.tar.zst", "gpkg"}
    model = NormalizedRecipe.from_mapping(_sample_recipe())

    rpm_files = RPM_BACKEND.render(
        model, TargetSpec(name="el10", format="rpm", architectures=("x86_64",), raw={})
    )
    assert "hello-tuna.spec" in rpm_files

    deb_files = DEB_BACKEND.render(
        model, TargetSpec(name="ubuntu", format="deb", architectures=("amd64",), raw={})
    )
    assert {"debian/control", "debian/rules", "debian/changelog"} <= set(deb_files)

    arch_files = PKGBUILD_BACKEND.render(
        model, TargetSpec(name="arch", format="pkg.tar.zst", architectures=("x86_64",), raw={})
    )
    assert "PKGBUILD" in arch_files


def test_custom_backend_can_plug_into_render_for_target() -> None:
    class MockBackend:
        format_name = "rpm"

        def validate_recipe(self, recipe, *, requested_targets, targets, root):
            return None

        def render(self, recipe, target, *, root=ROOT, targets_path=None):
            return {f"{recipe.name}.{target.name}.mock": "ok\n"}

    rendered = render_for_target(
        _sample_recipe(), "el10", backends={"rpm": MockBackend()}
    )
    assert rendered == {"hello-tuna.el10.mock": "ok\n"}


def test_shell_syntax_policy_controls_escaping_explicitly() -> None:
    recipe = _sample_recipe()
    recipe["build"] = {"environment": {"PKG_CONFIG_PATH": "${PWD}/lib/pkgconfig"}}
    recipe["install"] = {
        "generated_files": [
            {
                "destination": "usr/share/pkgconfig/demo.pc",
                "content": "prefix=/usr\ndatarootdir=${prefix}/share\n",
            }
        ],
        "directories": [{"source": ".", "destination": "usr/share/demo"}],
    }
    model = NormalizedRecipe.from_mapping(recipe)

    posix_install = install_commands(model, "%{buildroot}", syntax=ShellSyntax.POSIX_SHELL)
    make_install = install_commands(model, "debian/hello-tuna", syntax=ShellSyntax.MAKE_RECIPE)
    assert "'datarootdir=${prefix}/share'" in posix_install
    assert "'datarootdir=$${prefix}/share'" in make_install

    posix_env = environment_exports(model, syntax=ShellSyntax.POSIX_SHELL)
    make_env = environment_exports(model, syntax=ShellSyntax.MAKE_ASSIGNMENT)
    assert posix_env == "export PKG_CONFIG_PATH='${PWD}/lib/pkgconfig'"
    assert make_env == "export PKG_CONFIG_PATH := $${PWD}/lib/pkgconfig"

    posix_dirs = install_directories(model, "%{buildroot}", syntax=ShellSyntax.POSIX_SHELL)
    make_dirs = install_directories(model, "debian/hello-tuna", syntax=ShellSyntax.MAKE_RECIPE)
    assert "cp -a ./." in posix_dirs
    assert '[ "$$entry" = "./debian" ] && continue' in make_dirs


def test_validate_common_is_format_neutral_and_backends_validate_format_contracts() -> None:
    recipe = _sample_recipe()
    recipe["outputs"] = {
        "deb": {
            "packages": [
                {"name": "libdemo0", "files": ["usr/lib/libdemo.so.0"]},
                {"name": "libdemo-dev", "files": ["usr/include/demo.h"]},
            ]
        }
    }
    model = validate_common(recipe)
    with pytest.raises(SystemExit):
        DEB_BACKEND.validate_recipe(
            model, requested_targets=model.targets, targets={}, root=ROOT
        )

    custom_recipe = _sample_recipe()
    custom_recipe["targets"] = ["gentoo"]
    model = validate_common(custom_recipe)
    targets = {
        "gentoo": TargetSpec(name="gentoo", format="gpkg", architectures=("amd64",), raw={})
    }
    with pytest.raises(SystemExit):
        EBUILD_BACKEND.validate_recipe(
            model, requested_targets=model.targets, targets=targets, root=ROOT
        )


def test_cli_validate_plan_render_and_verify(tmp_path: Path) -> None:
    recipe_path = tmp_path / "package.yaml"
    recipe_path.write_text(
        (ROOT / "packages" / "hello-tuna" / "package.yaml").read_text(encoding="utf-8")
        if (ROOT / "packages" / "hello-tuna" / "package.yaml").exists()
        else json.dumps({**_sample_recipe(), "verify": {"smoke": "hello-tuna --version"}}),
        encoding="utf-8",
    )

    validate_res = subprocess.run(
        [sys.executable, str(ROOT / "scripts/tideforge.py"), "validate", str(recipe_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert ": valid" in validate_res.stdout

    plan_res = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/tideforge.py"),
            "plan",
            str(recipe_path),
            "--target",
            "el10",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    plan_data = json.loads(plan_res.stdout)
    assert plan_data["package"] == "hello-tuna"
    assert plan_data["format"] == "rpm"

    out_dir = tmp_path / "rendered"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/tideforge.py"),
            "render",
            str(recipe_path),
            "--target",
            "ubuntu",
            "--output",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rules = out_dir / "debian" / "rules"
    assert rules.is_file()
    assert rules.stat().st_mode & 0o111

    verify_res = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/tideforge.py"),
            "verify",
            str(recipe_path),
            "--target",
            "el10",
            "--field",
            "smoke",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert verify_res.stdout.strip() == "hello-tuna --version"


def test_planner_and_cache_partition_compiler_backends(tmp_path: Path) -> None:
    plan_spec = importlib.util.spec_from_file_location(
        "plan_package_factory", ROOT / "scripts" / "plan-package-factory.py"
    )
    assert plan_spec and plan_spec.loader
    planner = importlib.util.module_from_spec(plan_spec)
    plan_spec.loader.exec_module(planner)

    assert planner.affected_formats({"scripts/tideforge_compiler/backends/rpm.py"}) == {"rpm"}
    assert planner.affected_formats({"scripts/tideforge_compiler/backends/deb.py"}) == {"deb"}
    assert planner.affected_formats({"scripts/tideforge_compiler/backends/pkgbuild.py"}) == {
        "pkg.tar.zst"
    }
    assert planner.affected_formats({"scripts/tideforge_compiler/backends/ebuild.py"}) == {"gpkg"}
    assert planner.affected_formats({"scripts/tideforge_compiler/model.py"}) is None

    cache_spec = importlib.util.spec_from_file_location(
        "tideforge_action_cache", ROOT / "scripts" / "tideforge-action-cache.py"
    )
    assert cache_spec and cache_spec.loader
    cache = importlib.util.module_from_spec(cache_spec)
    cache_spec.loader.exec_module(cache)

    recipe_path = ROOT / "packages" / "wayland-protocols" / "package.yaml"
    factory_path = ROOT / "manifests" / "package-factory.yaml"
    rpm_inputs = cache.action_inputs(
        argparse.Namespace(
            root=str(ROOT),
            recipe=str(recipe_path),
            factory=str(factory_path),
            target="el10",
            arch="x86_64",
            image="registry.example/build@sha256:" + "a" * 64,
            source_date_epoch=1_700_000_000,
            dependency_key=[],
        )
    )
    deb_inputs = cache.action_inputs(
        argparse.Namespace(
            root=str(ROOT),
            recipe=str(recipe_path),
            factory=str(factory_path),
            target="ubuntu",
            arch="amd64",
            image="registry.example/build@sha256:" + "a" * 64,
            source_date_epoch=1_700_000_000,
            dependency_key=[],
        )
    )
    assert "scripts/tideforge_compiler/backends/rpm.py" in rpm_inputs["renderer_inputs"]
    assert "scripts/tideforge_compiler/backends/deb.py" not in rpm_inputs["renderer_inputs"]
    assert "scripts/tideforge_compiler/backends/deb.py" in deb_inputs["renderer_inputs"]
    assert "scripts/tideforge_compiler/backends/rpm.py" not in deb_inputs["renderer_inputs"]
    assert "scripts/tideforge_compiler/model.py" in rpm_inputs["renderer_inputs"]
    assert "scripts/tideforge_compiler/model.py" in deb_inputs["renderer_inputs"]
