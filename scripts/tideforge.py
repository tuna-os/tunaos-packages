#!/usr/bin/env python3
"""Tideforge: CLI and composition root for the TunaOS package-factory compiler.

Normalizes declarative `package.yaml` recipes into typed models, runs
format-neutral and backend-specific validation, and dispatches rendering to
independent format backends under `scripts/tideforge_compiler/`.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import artifact_contract  # noqa: E402
import factory_contract  # noqa: E402
from tideforge_compiler import (  # noqa: E402
    BACKENDS,
    DIST_GIT_RAW_REF,
    RECIPE_VERSION,
    VALID_BUILD_SYSTEMS,
    NormalizedRecipe,
    RendererBackend,
    ShellSyntax,
    TargetSpec,
    autoreconf_enabled,
    build_environment,
    build_environment_exports,
    build_option,
    cargo_build_flags,
    cargo_config_commands,
    cargo_lock_flag,
    cargo_options,
    cell_peer_recipes,
    cmake_generator,
    cmake_options,
    configure_options,
    custom_commands,
    debug_package_enabled,
    deduplicate,
    fail,
    generated_file_content_argument,
    go_build_command,
    go_module_mode,
    go_options,
    implied_capabilities,
    load_yaml,
    make_environment_exports,
    meson_options,
    meson_options_list,
    portable_payload_contract,
    prepare_commands,
    provides_entries,
    render_for_target,
    source_entries,
    source_filename,
    target_custom_commands,
    validate_source,
    validate_verify,
    verify_metadata,
    with_build_environment,
)
from tideforge_compiler import commands as _commands  # noqa: E402
from tideforge_compiler import model as _model  # noqa: E402
from tideforge_compiler import targets as _targets  # noqa: E402
from tideforge_compiler import validation as _validation  # noqa: E402
from tideforge_compiler.backends import (  # noqa: E402
    GENTOO_BUILD_SYSTEMS,
    GENTOO_DOCOMPRESS_DIRS,
    GENTOO_LICENSES,
    GENTOO_PRERELEASE,
    GENTOO_REPO_NAME,
    GITHUB_ARCHIVE,
    NATIVE_ARCH_INPUT_BOUND,
    NATIVE_ARCH_PATCH_BOUND,
    UPSTREAM_PACKAGING_FORMATS,
    UPSTREAM_PACKAGING_SUITES,
    alma_compiler_recipe_guard,
    ebuild_list,
    ebuild_string,
    gentoo_atom,
    gentoo_category,
    gentoo_distfile,
    gentoo_license,
    gentoo_name,
    gentoo_pf,
    gentoo_version,
    gentoo_wave,
    gentoo_wave_recipes,
    pacman_version,
    rpm_build_lines,
    rpm_ldconfig_scriptlets,
    rpm_source_field,
    rpm_subpackage_block,
    rust_version,
    ships_a_shared_library,
    validate_deb_packages,
)
from tideforge_compiler.backends import deb as _deb  # noqa: E402
from tideforge_compiler.backends import ebuild as _ebuild  # noqa: E402
from tideforge_compiler.backends import pkgbuild as _pkgbuild  # noqa: E402
from tideforge_compiler.backends import rpm as _rpm  # noqa: E402

ROOT = _SCRIPTS_DIR.parent
TARGETS = ROOT / "manifests" / "package-factory.yaml"


def load_targets() -> dict[str, dict[str, Any]]:
    return _targets.load_targets(TARGETS)


def load_dependency_catalog() -> dict[str, Any]:
    return _targets.load_dependency_catalog(TARGETS)


def resolve_capabilities(capabilities: list[str], target: str) -> list[str]:
    return _targets.resolve_capabilities(capabilities, target, targets_path=TARGETS)


def target_dependencies(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> list[str]:
    return _targets.target_dependencies(recipe, target, targets_path=TARGETS)


def target_runtime_dependencies(
    recipe: Mapping[str, Any] | NormalizedRecipe, target: str
) -> list[str]:
    return _targets.target_runtime_dependencies(recipe, target, targets_path=TARGETS)


def target_recipe(recipe: Mapping[str, Any], target: str | None) -> dict[str, Any]:
    return _model.target_recipe(recipe, target, targets_path=TARGETS)


def install_commands(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    destination_root: str,
    *,
    make_escape: bool = False,
) -> str:
    syntax = ShellSyntax.MAKE_RECIPE if make_escape else ShellSyntax.POSIX_SHELL
    return _commands.install_commands(recipe, destination_root, syntax=syntax)


def install_directories(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    destination_root: str,
    *,
    exclude_generated_debian: bool = False,
) -> str:
    return _commands.install_directories(
        recipe,
        destination_root,
        exclude_generated_debian=exclude_generated_debian,
    )


def upstream_deb_packaging(recipe: Mapping[str, Any] | NormalizedRecipe) -> dict[str, Any] | None:
    return _deb.upstream_deb_packaging(recipe, root=ROOT)


def native_deb_source(recipe: Mapping[str, Any] | NormalizedRecipe) -> dict[str, Any] | None:
    return _deb.native_deb_source(recipe, root=ROOT)


def arch_install_script(recipe: Mapping[str, Any] | NormalizedRecipe) -> tuple[str, str] | None:
    return _pkgbuild.arch_install_script(recipe, root=ROOT)


def native_arch_pkgbuild(recipe: Mapping[str, Any] | NormalizedRecipe) -> dict[str, Any] | None:
    return _pkgbuild.native_arch_pkgbuild(recipe, root=ROOT)


def arch_metadata(recipe: Mapping[str, Any] | NormalizedRecipe) -> dict[str, list[str]]:
    return _pkgbuild.arch_metadata(recipe, root=ROOT)


def validate(recipe: Mapping[str, Any], target: str | None = None) -> None:
    _validation.validate(recipe, target, root=ROOT, targets_path=TARGETS)


def render_rpm(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> dict[str, str]:
    return _rpm.render_rpm(recipe, target, root=ROOT, targets_path=TARGETS)


def render_deb(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> dict[str, str]:
    return _deb.render_deb(recipe, target, root=ROOT, targets_path=TARGETS)


def render_pkgbuild(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> dict[str, str]:
    return _pkgbuild.render_pkgbuild(recipe, target, root=ROOT, targets_path=TARGETS)


def render_ebuild(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> dict[str, str]:
    return _ebuild.render_ebuild(recipe, target, root=ROOT, targets_path=TARGETS)


def render(recipe: Mapping[str, Any] | NormalizedRecipe, target: str) -> dict[str, str]:
    return render_for_target(recipe, target, root=ROOT, targets_path=TARGETS)


def main() -> None:
    parser = argparse.ArgumentParser(prog="tideforge")
    commands = parser.add_subparsers(dest="command", required=True)
    validate_parser = commands.add_parser("validate")
    validate_parser.add_argument("recipe", type=Path)
    plan_parser = commands.add_parser("plan")
    plan_parser.add_argument("recipe", type=Path)
    plan_parser.add_argument("--target", required=True)
    render_parser = commands.add_parser("render")
    render_parser.add_argument("recipe", type=Path)
    render_parser.add_argument("--target", required=True)
    render_parser.add_argument("--output", required=True, type=Path)
    verify_parser = commands.add_parser("verify")
    verify_parser.add_argument("recipe", type=Path)
    verify_parser.add_argument("--target", required=True)
    verify_parser.add_argument(
        "--field",
        required=True,
        choices=["smoke", "install_name", "deferred_runtime_dependencies"],
    )
    peers_parser = commands.add_parser(
        "peers", help="recipes this recipe's cell builds first (ci.peers), one path per line"
    )
    peers_parser.add_argument("recipe", type=Path)
    peers_parser.add_argument("--target", required=True)
    args = parser.parse_args()
    recipe = load_yaml(args.recipe)
    target = getattr(args, "target", None)
    validate(recipe, target)
    if args.command == "validate":
        print(f"{args.recipe}: valid")
    elif args.command == "plan":
        print(
            json.dumps(
                {
                    "package": recipe["name"],
                    "target": target,
                    "build_dependencies": target_dependencies(recipe, target),
                    "format": load_targets()[target]["format"],
                },
                indent=2,
            )
        )
    elif args.command == "peers":
        for path in cell_peer_recipes(args.recipe, target):
            print(path)
    elif args.command == "verify":
        value = verify_metadata(recipe, target).get(args.field)
        if args.field == "deferred_runtime_dependencies":
            print("\n".join(value or ()))
        elif not value or not str(value).strip():
            fail(f"{args.recipe}: no verify.{args.field} for target {target}")
        elif isinstance(value, list | tuple):
            print("\n".join(value))
        else:
            print(value)
    else:
        for relative_path, content in render(recipe, target).items():
            destination = args.output / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content)
            if destination.name == "rules":
                destination.chmod(0o755)
        print(f"Rendered {recipe['name']} for {target} into {args.output}")


__all__ = [
    "BACKENDS",
    "DIST_GIT_RAW_REF",
    "GENTOO_DOCOMPRESS_DIRS",
    "GENTOO_LICENSES",
    "GENTOO_PRERELEASE",
    "GENTOO_REPO_NAME",
    "GITHUB_ARCHIVE",
    "NATIVE_ARCH_INPUT_BOUND",
    "NATIVE_ARCH_PATCH_BOUND",
    "NormalizedRecipe",
    "RECIPE_VERSION",
    "ROOT",
    "RendererBackend",
    "ShellSyntax",
    "TARGETS",
    "TargetSpec",
    "UPSTREAM_PACKAGING_FORMATS",
    "UPSTREAM_PACKAGING_SUITES",
    "VALID_BUILD_SYSTEMS",
    "alma_compiler_recipe_guard",
    "arch_install_script",
    "arch_metadata",
    "artifact_contract",
    "autoreconf_enabled",
    "build_environment",
    "build_environment_exports",
    "build_option",
    "cargo_build_flags",
    "cargo_config_commands",
    "cargo_lock_flag",
    "cargo_options",
    "cell_peer_recipes",
    "cmake_generator",
    "cmake_options",
    "configure_options",
    "custom_commands",
    "debug_package_enabled",
    "deduplicate",
    "ebuild_list",
    "ebuild_string",
    "factory_contract",
    "fail",
    "generated_file_content_argument",
    "gentoo_category",
    "GENTOO_BUILD_SYSTEMS",
    "gentoo_license",
    "gentoo_name",
    "gentoo_atom",
    "gentoo_wave",
    "gentoo_wave_recipes",
    "gentoo_distfile",
    "gentoo_pf",
    "gentoo_version",
    "go_build_command",
    "go_module_mode",
    "go_options",
    "implied_capabilities",
    "install_commands",
    "install_directories",
    "load_dependency_catalog",
    "load_targets",
    "load_yaml",
    "main",
    "make_environment_exports",
    "meson_options",
    "meson_options_list",
    "native_arch_pkgbuild",
    "native_deb_source",
    "pacman_version",
    "portable_payload_contract",
    "prepare_commands",
    "provides_entries",
    "render",
    "render_deb",
    "render_ebuild",
    "render_pkgbuild",
    "render_rpm",
    "resolve_capabilities",
    "rpm_build_lines",
    "rpm_ldconfig_scriptlets",
    "rpm_source_field",
    "rpm_subpackage_block",
    "rust_version",
    "ships_a_shared_library",
    "source_entries",
    "source_filename",
    "target_custom_commands",
    "target_dependencies",
    "target_recipe",
    "target_runtime_dependencies",
    "upstream_deb_packaging",
    "validate",
    "validate_deb_packages",
    "validate_source",
    "validate_verify",
    "verify_metadata",
    "with_build_environment",
]


if __name__ == "__main__":
    main()
