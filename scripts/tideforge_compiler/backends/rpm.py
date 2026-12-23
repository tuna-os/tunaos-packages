"""RPM spec backend for the Tideforge compiler."""
from __future__ import annotations

import json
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
    debug_package_enabled,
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


def rpm_source_field(source: Mapping[str, Any], index: int = 0) -> str:
    """Format an RPM SourceN field, preserving dist-git provenance when safe."""
    filename = source_filename(source, index)
    url = str(source["url"])
    if Path(url.split("?", 1)[0]).name == filename:
        return f"{filename}::{url}"
    return filename


def rpm_build_lines(
    build_system: str, recipe: Mapping[str, Any] | NormalizedRecipe | None = None
) -> tuple[str, str]:
    """Return RPM %build and %install command blocks for a build system."""
    target_recipe_obj: Mapping[str, Any] | NormalizedRecipe = recipe or {}
    if build_system == "meson":
        options = meson_options(target_recipe_obj)
        return f"%meson {options}\n%meson_build".rstrip(), "%meson_install"
    if build_system == "autotools":
        exports = environment_exports(target_recipe_obj, syntax=ShellSyntax.POSIX_SHELL)
        prefix = f"{exports}\n" if exports else ""
        prefix += "autoreconf -fi\n" if autoreconf_enabled(target_recipe_obj) else ""
        options = configure_options(target_recipe_obj)
        return (
            f"{prefix}%configure {options}\n%make_build".rstrip(),
            "%make_install\nfind %{buildroot} -type f -name '*.la' -delete",
        )
    if build_system == "cargo":
        return "%cargo_build", "%cargo_install"
    if build_system == "go":
        return (
            go_build_command(target_recipe_obj, "%{name}", "."),
            "install -Dm0755 %{name} %{buildroot}%{_bindir}/%{name}",
        )
    if build_system == "data":
        return ":", ":"
    if build_system == "python":
        return "%pyproject_wheel", "%pyproject_install"
    if build_system == "custom":
        return (
            custom_commands(target_recipe_obj, "build"),
            custom_commands(target_recipe_obj, "install", "%{buildroot}"),
        )
    options = " ".join(
        filter(None, [cmake_generator(target_recipe_obj), cmake_options(target_recipe_obj)])
    )
    return f"%cmake {options}\n%cmake_build".rstrip(), "%cmake_install"


def ships_a_shared_library(paths: list[str]) -> bool:
    """Whether a file list installs a versioned shared library."""
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if ".so" not in name:
            continue
        tail = name.split(".so", 1)[1]
        if tail.startswith(".") or tail.startswith("*"):
            return True
    return False


def rpm_ldconfig_scriptlets(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """`%post`/`%postun` ldconfig for every RPM subpackage shipping a library."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    rpm_output = raw.get("outputs", {}).get("rpm", {})
    blocks: list[str] = []
    if ships_a_shared_library(list(rpm_output.get("files", raw["files"]["common"]))):
        blocks.append("%post -p /sbin/ldconfig")
        blocks.append("%postun -p /sbin/ldconfig")
    for subpackage in rpm_output.get("subpackages", []):
        if ships_a_shared_library(list(subpackage.get("files", []))):
            blocks.append(f"%post {subpackage['name']} -p /sbin/ldconfig")
            blocks.append(f"%postun {subpackage['name']} -p /sbin/ldconfig")
    return "\n".join(blocks)


def rpm_subpackage_block(subpackage: Mapping[str, Any]) -> str:
    """Render `%package` and `%description` sections for one RPM subpackage."""
    header = [f"%package {subpackage['name']}", f"Summary: {subpackage['summary']}"]
    for dependency in subpackage.get("requires", []):
        header.append(f"Requires: {dependency}")
    header.append("")
    header.append(f"%description {subpackage['name']}")
    header.append(subpackage.get("description", subpackage["summary"]))
    header.append("")
    return "\n".join(header)


def rpm_relations(recipe: Mapping[str, Any] | NormalizedRecipe) -> list[str]:
    """Validated `outputs.rpm` package relations, as spec preamble lines."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    rpm_output = raw.get("outputs", {}).get("rpm", {})
    lines: list[str] = []
    for key in ("provides", "obsoletes", "conflicts"):
        values = rpm_output.get(key, [])
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() and value.isprintable() for value in values
        ):
            fail(f"outputs.rpm.{key} must be a list of non-empty single-line strings")
        if len(values) != len(set(values)):
            fail(f"outputs.rpm.{key} must not repeat entries")
        lines += [f"{key.capitalize() + ':':<15} {value}" for value in values]
    return lines


def alma_compiler_recipe_guard(recipe: Mapping[str, Any] | NormalizedRecipe) -> None:
    """Reject authored compiler resets; upstream build behavior still needs proof."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    build = raw.get("build", {})
    environment = build.get("environment", {})
    for name, value in environment.items():
        if name == "CARGO_ENCODED_RUSTFLAGS":
            fail("Alma encoded Rust flags require measured compiler adapter")
        if re.search(r"(?:-march=|-mcpu=|target-cpu=|target-feature=|GOAMD64=)", value):
            fail("Alma recipe CPU overrides must be expressed by compiler policy")
    material = json.dumps(
        {key: value for key, value in build.items() if key != "environment"}, sort_keys=True
    )
    material = re.sub(r'-mtls-dialect=gnu2(?=\s|["\\]|$)', "", material)
    if re.search(
        r"(?:-march=|-mcpu=|target-cpu=|target-feature=|GOAMD64=|(?:CFLAGS|CXXFLAGS|RUSTFLAGS|CPPFLAGS|FCFLAGS|FFLAGS|CC|CXX|FC|CMAKE_C_FLAGS|CMAKE_CXX_FLAGS)\s*=|\s-m(?!no-|tune=|64)[a-zA-Z])",
        material,
    ):
        fail("Alma build commands/options may not override CPU policy")


def render_rpm(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    target: str | TargetSpec,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
) -> dict[str, str]:
    """Render an RPM `.spec` file for the given recipe and target."""
    target_name = target.name if isinstance(target, TargetSpec) else target
    model = ensure_model(recipe).for_target(target_name, targets_path=targets_path)
    alma_environment: str | None = None
    if target_name in {"alma10", "alma10-kitten"}:
        alma_compiler_recipe_guard(model)
        alma_environment = environment_exports(model, syntax=ShellSyntax.POSIX_SHELL)
        model = model.with_cleared_environment()
    raw = model.raw
    build, install = rpm_build_lines(model.build_system, model)
    prepare = prepare_commands(model)
    if prepare:
        build = f"{prepare}\n{build}"
    if model.build_system == "go":
        workdir = build_option(model, "working_directory", ".")
        binary = build_option(model, "binary", model.name)
        package = build_option(model, "go_package", ".")
        build = (
            f"{prepare + chr(10) if prepare else ''}cd {workdir}\n"
            f"{with_build_environment(model, go_build_command(model, binary, package))}"
        )
        install = f"install -Dm0755 {workdir}/{binary} %{{buildroot}}%{{_bindir}}/{binary}"
    elif model.build_system == "cargo":
        workdir, cargo_package, binary = cargo_options(model)
        selector = f" --package {cargo_package}" if cargo_package else ""
        environment = " ".join(
            filter(None, [build_environment(model), "CARGO_PROFILE_RELEASE_DEBUG=1"])
        )
        prelude = "\n".join(filter(None, [prepare_commands(model), cargo_config_commands(model)]))
        build = (
            f"cd {workdir}\n{prelude + chr(10) if prelude else ''}{environment} cargo build "
            f"--release{cargo_lock_flag(model)}{cargo_build_flags(model)}{selector}"
        )
        install = (
            f"install -Dm0755 {workdir}/target/release/{binary} %{{buildroot}}%{{_bindir}}/{binary}"
        )
    elif model.build_system == "custom":
        build = custom_build_script(model, target=target_name)
        install = custom_commands(model, "install", "%{buildroot}", target_name)
    if alma_environment is not None:
        policy = (root / "scripts/alma-compiler-policy.sh").read_text().replace("%", "%%")
        build = "\n".join(
            filter(
                None,
                [
                    "%set_build_flags",
                    alma_environment,
                    "export "
                    'TUNAOS_COMPILER_EVIDENCE_DIR="${TUNAOS_COMPILER_EVIDENCE_DIR:-%{_builddir}/tunaos-compiler-evidence}"',
                    policy,
                    "tunaos_alma_compiler_policy %{_target_cpu}",
                    build,
                ],
            )
        )
    requires = "\n".join(
        f"BuildRequires: {dep}"
        for dep in target_dependencies(model, target_name, targets_path=targets_path)
    )
    runtime_requires = "\n".join(
        f"Requires:       {dep}"
        for dep in target_runtime_dependencies(model, target_name, targets_path=targets_path)
    )
    relations = "\n".join(
        [f"Provides:       {dep}" for dep in provides_entries(model)] + rpm_relations(model)
    )
    rpm_output = raw.get("outputs", {}).get("rpm", {})
    files = "\n".join(
        f"/{path.lstrip('/')}" for path in rpm_output.get("files", raw["files"]["common"])
    )
    subpackage_definitions = "\n".join(
        rpm_subpackage_block(subpackage)
        for subpackage in rpm_output.get("subpackages", [])
    )
    subpackage_files = "\n".join(
        f"%files {subpackage['name']}\n"
        + "\n".join(f"/{path.lstrip('/')}" for path in subpackage["files"])
        + "\n"
        for subpackage in rpm_output.get("subpackages", [])
    )
    source_directory = raw["source"].get("directory", "%{name}-%{version}")
    prep = (
        "%setup -q -c -n %{name}-%{version}"
        if source_directory == "."
        else f"%autosetup -n {source_directory}"
    )
    auxiliary_sources = source_entries(model, target_name)[1:]
    if auxiliary_sources:
        unpack_auxiliary = "\n".join(
            (
                f"mkdir -p {shlex.quote(source['destination'])}\n"
                f"tar --extract --file %{{SOURCE{index}}} "
                f"--strip-components={source.get('strip_components', 1)} --directory "
                f"{shlex.quote(source['destination'])}"
                if source.get("extract", True)
                else f"install -Dm0644 %{{SOURCE{index}}} {shlex.quote(source['destination'])}"
            )
            for index, source in enumerate(auxiliary_sources, start=1)
        )
        prep = f"{prep}\n{unpack_auxiliary}"
    extra_install = "\n".join(
        filter(
            None,
            [
                install_commands(model, "%{buildroot}", syntax=ShellSyntax.POSIX_SHELL),
                install_directories(model, "%{buildroot}", syntax=ShellSyntax.POSIX_SHELL),
            ],
        )
    )
    rpm_preamble = ""
    if model.build_system in {"go", "data", "custom", "python"} or not debug_package_enabled(model):
        rpm_preamble = "%global debug_package %{nil}\n"
    if model.build_system == "cmake" and cmake_generator(model):
        rpm_preamble += "%global __builder %__ninja\n"
    ldconfig_scriptlets = rpm_ldconfig_scriptlets(model)
    auxiliary_sources_str = "".join(
        f"Source{index}:        {rpm_source_field(source, index)}\n"
        for index, source in enumerate(auxiliary_sources, start=1)
    )
    spec = f"""{rpm_preamble}Name:           {raw['name']}
Version:        {raw['version']}
Release:        {raw.get('release', 1)}%{{?dist}}
Summary:        {raw['summary']}
License:        {raw['license']}
Source0:        {rpm_source_field(raw['source'], 0)}
{auxiliary_sources_str}{requires}
{runtime_requires}
{relations}

%description
{raw['description']}

{subpackage_definitions}

%prep
{prep}

%build
{build}

%install
{install}
{extra_install}

{ldconfig_scriptlets}

%files
{files}

{subpackage_files}

%changelog
* Sat Jul 25 2026 TunaOS Package Factory <packages@tunaos.org> - {raw['version']}-{raw.get('release', 1)}
- Generated from package.yaml
"""
    return {f"{raw['name']}.spec": spec}


class RpmBackend:
    """Renderer backend for RPM targets."""

    format_name = "rpm"

    def validate_recipe(
        self,
        recipe: NormalizedRecipe,
        *,
        requested_targets: tuple[str, ...],
        targets: Mapping[str, TargetSpec],
        root: Path,
    ) -> None:
        rpm_relations(recipe)

    def render(
        self,
        recipe: NormalizedRecipe,
        target: TargetSpec,
        *,
        root: Path = DEFAULT_ROOT,
        targets_path: Path | None = None,
    ) -> dict[str, str]:
        return render_rpm(recipe, target, root=root, targets_path=targets_path)


BACKEND = RpmBackend()
