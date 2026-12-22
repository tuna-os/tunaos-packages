"""Arch Linux PKGBUILD backend for the Tideforge compiler."""
from __future__ import annotations

import hashlib
import re
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..commands import (
    ShellSyntax,
    autoreconf_enabled,
    build_environment,
    build_option,
    cargo_build_flags,
    cargo_config_commands,
    cargo_lock_flag,
    cargo_options,
    cmake_generator,
    cmake_options,
    configure_options,
    custom_build_script,
    custom_commands,
    environment_exports,
    go_build_command,
    install_commands,
    install_directories,
    meson_options,
    prepare_commands,
    with_build_environment,
)
from ..errors import fail
from ..model import (
    NormalizedRecipe,
    ensure_model,
    provides_entries,
    source_entries,
    source_filename,
)
from ..targets import DEFAULT_ROOT, TargetSpec, target_dependencies, target_runtime_dependencies

NATIVE_ARCH_INPUT_BOUND = 1024 * 1024
NATIVE_ARCH_PATCH_BOUND = 16


def pacman_version(version: str) -> str:
    """Return the Arch `pkgver` for a recipe version."""
    return str(version).replace("~", "")


def arch_install_script(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    root: Path = DEFAULT_ROOT,
) -> tuple[str, str] | None:
    """Return a reviewed recipe-owned pacman scriptlet without regenerating it."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    metadata = raw.get("outputs", {}).get("arch", {})
    if not isinstance(metadata, dict) or "install_script" not in metadata:
        return None
    script = metadata["install_script"]
    if not isinstance(script, dict) or set(script) != {"path", "sha256"}:
        fail("outputs.arch.install_script requires path and sha256")
    path = Path(str(script["path"]))
    owner = root / "packages" / raw["name"]
    source = root / path
    if (
        path.is_absolute()
        or any(part in {"", ".", ".."} for part in str(path).split("/"))
        or not path.name.endswith(".install")
        or source.is_symlink()
        or not source.resolve().is_relative_to(owner.resolve())
        or not source.is_file()
    ):
        fail("Arch install script must be a recipe-owned regular .install file")
    payload = source.read_bytes()
    if hashlib.sha256(payload).hexdigest() != script["sha256"]:
        fail("Arch install script checksum mismatch")
    if b"\0" in payload:
        fail("Arch install script must be UTF-8 shell text")
    try:
        content = payload.decode("utf-8")
    except UnicodeDecodeError:
        fail("Arch install script must be UTF-8 shell text")
    return f"{raw['name']}.install", content


def native_arch_pkgbuild(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    root: Path = DEFAULT_ROOT,
) -> dict[str, Any] | None:
    """Keep maintained native Arch packaging instead of flattening split outputs."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    arch = raw.get("outputs", {}).get("arch", {})
    if "native_pkgbuild" not in arch:
        return None
    native = arch["native_pkgbuild"]
    required = {"path", "sha256", "packages", "files"}
    if (
        not isinstance(native, dict)
        or not required <= set(native)
        or set(native) - required - {"optional_packages"}
    ):
        fail("outputs.arch.native_pkgbuild requires path, sha256, packages and files")
    if raw.get("targets") != ["arch"]:
        fail("native Arch packaging requires the Arch target only")
    packages = native["packages"]
    optional = native.get("optional_packages", [])
    if not isinstance(packages, list) or not packages or not isinstance(optional, list):
        fail("native Arch required and optional packages must be lists")
    all_names = packages + optional
    if (
        not all(
            isinstance(name, str) and re.fullmatch(r"[a-z0-9][a-z0-9+._-]*", name)
            for name in all_names
        )
        or len(set(all_names)) != len(all_names)
        or raw["name"] not in packages
    ):
        fail("native Arch packages must uniquely name the recipe and every split output")
    if not isinstance(native["files"], list) or len(native["files"]) > NATIVE_ARCH_PATCH_BOUND:
        fail("native Arch files must be a list of at most 16 patches")
    directory = Path("packages") / raw["name"]
    inputs = [{"path": native["path"], "sha256": native["sha256"]}, *native["files"]]
    seen_names: set[str] = set()
    for index, item in enumerate(inputs):
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            fail("native Arch inputs require path and sha256")
        path = Path(str(item["path"]))
        expected_parent = directory if index == 0 else directory / "patches"
        if (
            path.is_absolute()
            or ".." in path.parts
            or path.parent != expected_parent
            or (index == 0 and path.name != "PKGBUILD")
            or (index != 0 and path.suffix != ".patch")
            or path.name in seen_names
        ):
            fail("native Arch inputs must be the recipe's PKGBUILD and distinct owned patches")
        absolute = root / path
        if (
            not absolute.is_file()
            or absolute.is_symlink()
            or not absolute.resolve().is_relative_to((root / directory).resolve())
        ):
            fail("native Arch input must be a regular file inside its owned recipe")
        with absolute.open("rb") as stream:
            content = stream.read(NATIVE_ARCH_INPUT_BOUND + 1)
        if len(content) > NATIVE_ARCH_INPUT_BOUND:
            fail("native Arch input exceeds its 1 MiB bound")
        if hashlib.sha256(content).hexdigest() != item["sha256"]:
            fail("native Arch input checksum mismatch")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            fail("native Arch input must be UTF-8 text")
        seen_names.add(path.name)
    return native


def arch_metadata(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    root: Path = DEFAULT_ROOT,
) -> dict[str, list[str]]:
    """Native pacman replacement relations and exact config-file paths."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    metadata = raw.get("outputs", {}).get("arch", {})
    if not isinstance(metadata, dict) or set(metadata) - {
        "conflicts",
        "replaces",
        "backup",
        "options",
        "install_script",
        "native_pkgbuild",
    }:
        fail(
            "outputs.arch supports conflicts, replaces, backup, options, install_script and "
            "native_pkgbuild"
        )
    arch_install_script(raw, root=root)
    arrays = {
        key: value
        for key, value in metadata.items()
        if key not in {"install_script", "native_pkgbuild"}
    }
    for key, values in arrays.items():
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value for value in values
        ):
            fail(f"outputs.arch.{key} must be a list of non-empty strings")
        if len(values) != len(set(values)):
            fail(f"outputs.arch.{key} must not repeat entries")
        if key == "backup":
            for value in values:
                if (
                    value.startswith("/")
                    or any(part in {"", ".", ".."} for part in value.split("/"))
                    or any(character.isspace() or ord(character) < 32 for character in value)
                    or any(character in value for character in "*?[]\\")
                    or value not in raw["files"]["common"]
                ):
                    fail("outputs.arch.backup must name exact relative files in files.common")
    return arrays


def render_pkgbuild(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    target: str | TargetSpec,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
) -> dict[str, str]:
    """Render an Arch PKGBUILD (plus optional `.install` / native files)."""
    target_name = target.name if isinstance(target, TargetSpec) else target
    model = ensure_model(recipe).for_target(target_name, targets_path=targets_path)
    raw = model.raw
    native = native_arch_pkgbuild(model, root=root)
    if native is not None:
        inputs = [{"path": native["path"]}, *native["files"]]
        return {
            Path(item["path"]).name: (root / item["path"]).read_bytes().decode("utf-8")
            for item in inputs
        }
    source_directory = raw["source"].get("directory", f"{raw['name']}-{raw['version']}")
    makedepends = " ".join(
        f"'{dependency}'"
        for dependency in target_dependencies(model, target_name, targets_path=targets_path)
    )
    depends = " ".join(
        f"'{dependency}'"
        for dependency in target_runtime_dependencies(
            model, target_name, targets_path=targets_path
        )
    )
    provides = " ".join(f"'{dependency}'" for dependency in provides_entries(model))
    native_metadata = "\n".join(
        f"{key}=({' '.join(shlex.quote(value) for value in values)})"
        for key, values in arch_metadata(model, root=root).items()
    )
    script = arch_install_script(model, root=root)
    if script:
        native_metadata += f"\ninstall={shlex.quote(script[0])}"
    sources = source_entries(model, target_name)
    source = raw["source"]["url"]
    if model.build_system == "cargo":
        workdir, cargo_package, binary = cargo_options(model)
        selector = f" --package {cargo_package}" if cargo_package else ""
        environment = " ".join(
            filter(None, [build_environment(model), "CARGO_PROFILE_RELEASE_DEBUG=1"])
        )
        prelude = "\n  ".join(
            filter(None, [prepare_commands(model), cargo_config_commands(model)])
        )
        cflags = "CFLAGS+=(' -ffat-lto-objects')"
        build = (
            f"cd {workdir}\n  {prelude + chr(10) + '  ' if prelude else ''}{cflags}\n"
            f"  {environment} cargo build "
            f"--release{cargo_lock_flag(model)}{cargo_build_flags(model)}{selector}"
        )
        install = (
            f'install -Dm0755 {workdir}/target/release/{binary} "$pkgdir/usr/bin/{binary}"'
        )
    elif model.build_system == "go":
        workdir = build_option(model, "working_directory", ".")
        binary = build_option(model, "binary", raw["name"])
        package = build_option(model, "go_package", ".")
        prepare = prepare_commands(model)
        build = (
            f"{prepare + chr(10) if prepare else ''}cd {workdir}\n"
            f"  {with_build_environment(model, go_build_command(model, binary, package))}"
        )
        install = f'install -Dm0755 {workdir}/{binary} "$pkgdir/usr/bin/{binary}"'
    elif model.build_system == "data":
        build = ":"
        install = ":"
    elif model.build_system == "python":
        build = "python -m build --wheel --no-isolation"
        install = 'python -m installer --destdir="$pkgdir" dist/*.whl'
    elif model.build_system == "custom":
        build = custom_build_script(model, target=target_name, separator="\n  ")
        install = custom_commands(model, "install", "$pkgdir", target_name)
    elif model.build_system == "meson":
        build = f"arch-meson build {meson_options(model)}\n  meson compile -C build".rstrip()
        install = 'DESTDIR="$pkgdir" meson install -C build'
    elif model.build_system == "autotools":
        exports = environment_exports(model, syntax=ShellSyntax.POSIX_SHELL)
        prefix = "".join(f"{line}\n  " for line in exports.splitlines())
        prefix += "autoreconf -fi\n  " if autoreconf_enabled(model) else ""
        build = f"{prefix}./configure --prefix=/usr {configure_options(model)}\n  make".rstrip()
        install = 'make DESTDIR="$pkgdir" install'
    else:
        options = " ".join(filter(None, [cmake_generator(model), cmake_options(model)]))
        build = (
            f"cmake -B build -S . -DCMAKE_INSTALL_PREFIX=/usr {options}\n  cmake --build build"
        ).rstrip()
        install = 'DESTDIR="$pkgdir" cmake --install build'
    extra_install = "\n".join(
        filter(
            None,
            [
                install_commands(model, "$pkgdir", syntax=ShellSyntax.POSIX_SHELL),
                install_directories(model, "$pkgdir", syntax=ShellSyntax.POSIX_SHELL),
            ],
        )
    )
    if extra_install:
        install = f"{install}\n  {extra_install.replace(chr(10), chr(10) + '  ')}"
    source_lines = "\n".join(
        f"  '{source_filename(item, index)}::{item['url']}'" for index, item in enumerate(sources)
    )
    checksum_lines = "\n".join(f"  '{item['sha256']}'" for item in sources)
    auxiliary_prepare = "\n  ".join(
        (
            f"mkdir -p {shlex.quote(item['destination'])}\n"
            f'  tar --extract --file "$srcdir/{source_filename(item, index)}" '
            f"--strip-components={item.get('strip_components', 1)} --directory "
            f"{shlex.quote(item['destination'])}"
            if item.get("extract", True)
            else (
                f'install -Dm0644 "$srcdir/{source_filename(item, index)}" '
                f"{shlex.quote(item['destination'])}"
            )
        )
        for index, item in enumerate(sources[1:], start=1)
    )
    pkgbuild = f"""# Generated by Tideforge; target-specific dependencies remain in package.yaml.
pkgname={raw['name']}
pkgver={pacman_version(raw['version'])}
pkgrel={raw.get('release', 1)}
pkgdesc={raw['summary']!r}
arch=('x86_64' 'aarch64')
url={source!r}
license=({raw['license']!r})
makedepends=({makedepends})
depends=({depends})
provides=({provides})
{native_metadata}
source=(
{source_lines}
)
sha256sums=(
{checksum_lines}
)

build() {{
  cd "$srcdir/{source_directory}"
  {auxiliary_prepare}
  {build}
}}

package() {{
  cd "$srcdir/{source_directory}"
  {install}
}}
"""
    files = {"PKGBUILD": pkgbuild}
    if script:
        files[script[0]] = script[1]
    return files


class PkgbuildBackend:
    """Renderer backend for Arch Linux pkg.tar.zst targets."""

    format_name = "pkg.tar.zst"

    def validate_recipe(
        self,
        recipe: NormalizedRecipe,
        *,
        requested_targets: tuple[str, ...],
        targets: Mapping[str, TargetSpec],
        root: Path,
    ) -> None:
        arch_metadata(recipe, root=root)
        native_arch_pkgbuild(recipe, root=root)

    def render(
        self,
        recipe: NormalizedRecipe,
        target: TargetSpec,
        *,
        root: Path = DEFAULT_ROOT,
        targets_path: Path | None = None,
    ) -> dict[str, str]:
        return render_pkgbuild(recipe, target, root=root, targets_path=targets_path)


BACKEND = PkgbuildBackend()
