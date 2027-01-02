"""Gentoo ebuild overlay backend for the Tideforge compiler."""
from __future__ import annotations

import re
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..commands import (
    ShellSyntax,
    build_environment_exports,
    custom_build_script,
    custom_commands,
    install_commands,
    install_directories,
    meson_options_list,
    prepare_commands,
)
from ..errors import fail
from ..model import (
    NormalizedRecipe,
    ensure_model,
    source_entries,
    source_filename,
)
from ..targets import (
    DEFAULT_ROOT,
    TargetSpec,
    load_targets,
    load_yaml,
    target_dependencies,
    target_runtime_dependencies,
)

GENTOO_REPO_NAME = "tunaos"
# Categories our recipes use that ::gentoo does not have. Portage refuses an
# ebuild whose category no repository lists. Every overlay carries the whole
# list because several recipes render into one overlay and overwrite this file.
GENTOO_OVERLAY_CATEGORIES = ("cosmic-base",)
GENTOO_DOCOMPRESS_DIRS = ("usr/share/doc/", "usr/share/man/", "usr/share/info/")
GENTOO_PRERELEASE = re.compile(
    r"(?P<base>[0-9][0-9.]*)~(?P<kind>alpha|beta|pre|rc)\.?(?P<number>[0-9]*)"
)
GENTOO_LICENSES = {
    "GPL-2.0-only": "GPL-2",
    "GPL-2.0-or-later": "GPL-2+",
    "GPL-3.0-only": "GPL-3",
    "GPL-3.0-or-later": "GPL-3+",
    "LGPL-2.1-or-later": "LGPL-2.1+",
    "LGPL-3.0-or-later": "LGPL-3+",
    "MIT": "MIT",
    "Apache-2.0": "Apache-2.0",
    "MPL-2.0": "MPL-2.0",
    "CC-BY-SA-4.0": "CC-BY-SA-4.0",
}
GENTOO_BUILD_SYSTEMS = {"custom", "meson"}


def gentoo_license(expression: str) -> str:
    """A recipe's SPDX expression as an ebuild LICENSE value.

    `A AND B` is Gentoo's plain `A B` (every license applies); `A OR B` is
    the `|| ( A B )` group. A name with no mapping returns an empty string so
    the caller reports it. Parentheses are not supported.
    """
    expression = str(expression).strip()
    if "(" in expression or ")" in expression:
        return ""
    if " OR " in expression:
        if " AND " in expression:
            return ""
        names = [GENTOO_LICENSES.get(part.strip()) for part in expression.split(" OR ")]
        return "" if not all(names) else f"|| ( {' '.join(names)} )"
    names = [GENTOO_LICENSES.get(part.strip()) for part in expression.split(" AND ")]
    return "" if not all(names) else " ".join(names)


def gentoo_version(version: str) -> str:
    """Return the ebuild PV for a recipe version (`1.0.0~beta.1` -> `1.0.0_beta1`)."""
    version = str(version)
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        return version
    match = GENTOO_PRERELEASE.fullmatch(version)
    if not match or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", match["base"]):
        fail(
            f"version {version!r} has no Gentoo PV spelling "
            "(digits and dots, optionally ~alpha|beta|pre|rc[.]N)"
        )
    return f"{match['base']}_{match['kind']}{match['number']}"


def gentoo_name(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """The ebuild's package name: `outputs.gpkg.name`, else the recipe name.

    Gentoo spells some COSMIC packages differently from the recipe
    (`cosmic-icon-theme` is `cosmic-base/cosmic-icons`).
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    name = raw.get("outputs", {}).get("gpkg", {}).get("name", raw["name"])
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9+_-]*", name):
        fail("outputs.gpkg.name must be a Gentoo package name such as cosmic-icons")
    return name


def gentoo_atom(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    return f"{gentoo_category(recipe)}/{gentoo_name(recipe)}"


def gentoo_wave(recipe: Mapping[str, Any] | NormalizedRecipe) -> list[str]:
    """`outputs.gpkg.wave`: sibling recipes built into the same cell (#1253).

    A COSMIC session package depends on other COSMIC packages that no binhost
    carries, so a one-recipe cell cannot resolve it. The recipe that declares a
    wave is the cell's head: the members render into its overlay and emerge
    together, and Portage orders them.
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    wave = raw.get("outputs", {}).get("gpkg", {}).get("wave", [])
    if not isinstance(wave, list) or not all(
        isinstance(item, str) and re.fullmatch(r"[a-z0-9][a-z0-9+._-]*", item) for item in wave
    ):
        fail("outputs.gpkg.wave must be a list of recipe names")
    if len(set(wave)) != len(wave):
        fail("outputs.gpkg.wave must not repeat recipes")
    if raw["name"] in wave:
        fail("outputs.gpkg.wave must not list the recipe itself")
    return wave


def gentoo_wave_recipes(recipe_path: Path) -> list[Path]:
    """The head recipe's path, then each wave member's `packages/<name>/package.yaml`."""
    recipe = load_yaml(recipe_path)
    paths = [recipe_path]
    for name in gentoo_wave(recipe):
        member = recipe_path.parent.parent / name / "package.yaml"
        if not member.is_file():
            fail(f"outputs.gpkg.wave names {name}, but {member} does not exist")
        paths.append(member)
    return paths


def gentoo_pf(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """`${PF}`: the PV plus `-rN` for a recipe release above 1."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    release = int(raw.get("release", 1))
    suffix = f"-r{release - 1}" if release > 1 else ""
    return f"{gentoo_name(raw)}-{gentoo_version(raw['version'])}{suffix}"


def gentoo_category(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    category = raw.get("outputs", {}).get("gpkg", {}).get("category")
    if not isinstance(category, str) or not re.fullmatch(r"[a-z0-9]+-[a-z0-9]+", category):
        fail("outputs.gpkg.category must name a Gentoo category such as gui-wm")
    return category


def gentoo_distfile(
    recipe: Mapping[str, Any] | NormalizedRecipe, source: Mapping[str, Any], index: int
) -> str:
    """A source's DISTDIR name: `${P}-<fetched filename>`.

    A vendored ebuild names its auxiliary distfiles itself (cargo.eclass finds
    a crate by its file name), so those keep the fetched filename.
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    if index and vendored_ebuild(raw):
        return source_filename(source, index)
    return (
        f"{raw['name']}-{gentoo_version(raw['version'])}-{source_filename(source, index)}"
    )


def vendored_ebuild(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """`outputs.gpkg.ebuild`: an admitted ebuild shipped instead of a generated one.

    The path is relative to the recipe's directory. A `files/` directory beside
    the ebuild goes into the overlay with it.
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    value = raw.get("outputs", {}).get("gpkg", {}).get("ebuild", "")
    if not isinstance(value, str) or (
        value and (not value.endswith(".ebuild") or value.startswith("/") or ".." in value)
    ):
        fail("outputs.gpkg.ebuild must be a relative path to an .ebuild file")
    return value


def overlay_skeleton() -> dict[str, str]:
    return {
        "profiles/repo_name": f"{GENTOO_REPO_NAME}\n",
        "profiles/categories": "".join(f"{item}\n" for item in GENTOO_OVERLAY_CATEGORIES),
        "metadata/layout.conf": "masters = gentoo\nthin-manifests = true\nsign-manifests = false\n",
    }


def render_vendored(model: NormalizedRecipe, root: Path) -> dict[str, str]:
    source = root / "packages" / model.raw["name"] / vendored_ebuild(model)
    if not source.is_file():
        fail(f"outputs.gpkg.ebuild: {source} does not exist")
    package = f"{gentoo_category(model)}/{gentoo_name(model)}"
    rendered = overlay_skeleton()
    rendered[f"{package}/{gentoo_pf(model)}.ebuild"] = source.read_text(encoding="utf-8")
    for path in sorted((source.parent / "files").glob("*")):
        rendered[f"{package}/files/{path.name}"] = path.read_text(encoding="utf-8")
    return rendered


def rust_version(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Validate and return `build.rust_version`."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    value = raw.get("build", {}).get("rust_version", "")
    if not isinstance(value, str):
        fail("build.rust_version must be a version such as 1.92")
    if value and not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", value):
        fail("build.rust_version must be a version such as 1.92")
    return value


def ebuild_string(value: str) -> str:
    """Escape a value for a double-quoted ebuild variable."""
    return re.sub(r'(["\\$`])', r"\\\1", value)


def ebuild_list(values: list[str]) -> str:
    return "".join(f"\n\t{value}" for value in values) + ("\n" if values else "")


def render_ebuild(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    target: str | TargetSpec,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
) -> dict[str, str]:
    """Render a one-package Gentoo overlay: the ebuild plus the repo skeleton."""
    target_name = target.name if isinstance(target, TargetSpec) else target
    model = ensure_model(recipe).for_target(target_name, targets_path=targets_path)
    raw = model.raw
    if vendored_ebuild(model):
        return render_vendored(model, root)
    if model.build_system not in GENTOO_BUILD_SYSTEMS:
        fail(f"{target_name}: the ebuild renderer supports build_system: custom or meson only")
    meson = model.build_system == "meson"
    name = raw["name"]
    category = gentoo_category(model)
    pf = gentoo_pf(model)
    license_name = gentoo_license(raw["license"])
    if not license_name:
        fail(f"license {raw['license']!r} has no Gentoo license mapping in GENTOO_LICENSES")
    capabilities = raw.get("dependencies", {}).get("build", {}).get("capabilities", [])
    uses_cargo = "rust" in capabilities
    minimum_rust = rust_version(model)
    if minimum_rust and not uses_cargo:
        fail("build.rust_version is set but the recipe does not need the rust capability")
    sources = source_entries(model, target_name)
    source_url = raw["source"]["url"]
    github = re.match(r"https://github\.com/[^/]+/[^/]+", source_url)
    homepage = github.group(0) if github else source_url
    source_directory = raw["source"].get("directory", f"{name}-{raw['version']}")
    workdir = "${WORKDIR}" if source_directory == "." else f"${{WORKDIR}}/{source_directory}"
    src_uri = ebuild_list(
        [
            f"{item['url']} -> {gentoo_distfile(model, item, index)}"
            for index, item in enumerate(sources)
        ]
    )
    unpack_lines = [f"unpack {shlex.quote(gentoo_distfile(model, sources[0], 0))}"]
    if len(sources) > 1:
        unpack_lines.append('cd "${S}" || die')
    for index, item in enumerate(sources[1:], start=1):
        destination = shlex.quote(item["destination"])
        distfile = f'"${{DISTDIR}}"/{shlex.quote(gentoo_distfile(model, item, index))}'
        if item.get("extract", True):
            unpack_lines.append(f"mkdir -p {destination} || die")
            unpack_lines.append(
                f"tar --extract --file {distfile}"
                f" --strip-components={item.get('strip_components', 1)}"
                f" --directory {destination} || die"
            )
        else:
            unpack_lines.append(f"install -Dm0644 {distfile} {destination} || die")
    if uses_cargo:
        unpack_lines.append("cargo_gen_config")
    build = install = ""
    if not meson:
        build = custom_build_script(model, target=target_name)
        install = "\n".join(
            filter(
                None,
                [
                    custom_commands(model, "install", "${D}", target_name),
                    install_commands(model, "${D}", syntax=ShellSyntax.POSIX_SHELL),
                    install_directories(model, "${D}", syntax=ShellSyntax.POSIX_SHELL),
                ],
            )
        )
    for script in (build, install):
        if re.search(r"^TIDEFORGE_EOF$", script, re.MULTILINE):
            fail("a build or install command collides with the ebuild heredoc delimiter")
    keep_uncompressed = [
        f"/{path.lstrip('/')}"
        for path in raw["files"]["common"]
        if path.lstrip("/").startswith(GENTOO_DOCOMPRESS_DIRS)
    ]
    if isinstance(target, TargetSpec):
        architectures = target.architectures
    else:
        architectures = tuple(load_targets(targets_path)[target_name]["architectures"])
    keywords = " ".join(sorted(architectures))
    runner = "cargo_env bash" if uses_cargo else "bash"
    rust_lines = f'RUST_MIN_VER="{minimum_rust}"\n' if minimum_rust else ""
    inherit_line = "inherit cargo\n\n" if uses_cargo else ""
    if meson:
        if uses_cargo:
            fail("a meson ebuild cannot also inherit cargo")
        ignored = [
            label for label, value in (
                ("build.prepare", prepare_commands(model)),
                ("build.environment", build_environment_exports(model)),
                ("install.commands", raw.get("install", {}).get("commands")),
                ("install.files", install_commands(model, "${D}", syntax=ShellSyntax.POSIX_SHELL)),
                ("install.directories", install_directories(model, "${D}", syntax=ShellSyntax.POSIX_SHELL)),
            ) if value
        ]
        if ignored:
            fail(
                "a meson ebuild installs only through meson_src_install and would "
                f"silently drop: {', '.join(ignored)}"
            )
        inherit_line = "inherit meson\n\n"
        options = "".join(f"\n\t\t{shlex.quote(o)}" for o in meson_options_list(model))
        configure_body = f"local emesonargs=({options}{chr(10) + chr(9) if options else ''})\n\tmeson_src_configure"
        compile_body, install_body = "meson_src_compile", "meson_src_install"
    else:
        configure_body = ":"
        compile_body = (
            f'{runner} -euo pipefail <<\'TIDEFORGE_EOF\' || die "build commands failed"\n'
            f"{build}\nTIDEFORGE_EOF"
        )
        install_body = (
            "env D=\"${D}\" bash -euo pipefail <<'TIDEFORGE_EOF' || die \"install commands failed\"\n"
            f"{install}\nTIDEFORGE_EOF"
        )
    docompress = f"\n\tdocompress -x {' '.join(keep_uncompressed)}" if keep_uncompressed else ""
    unpack_body = "\n\t".join(unpack_lines)
    ebuild = f"""# Generated by Tideforge from packages/{name}/package.yaml.
# Edit the recipe, not this file.

EAPI=8

{rust_lines}{inherit_line}DESCRIPTION="{ebuild_string(raw['summary'])}"
HOMEPAGE="{homepage}"
SRC_URI="{src_uri}"
S="{workdir}"

LICENSE="{license_name}"
SLOT="0"
KEYWORDS="{keywords}"
# The sources are pinned release assets, not mirrored on Gentoo's distfiles.
RESTRICT="mirror"

RDEPEND="{ebuild_list(target_runtime_dependencies(model, target_name, targets_path=targets_path))}"
DEPEND="${{RDEPEND}}"
BDEPEND="{ebuild_list(target_dependencies(model, target_name, targets_path=targets_path))}"

src_unpack() {{
\t{unpack_body}
}}

src_configure() {{
\t{configure_body}
}}

src_compile() {{
\t{compile_body}
}}

src_test() {{
\t:
}}

src_install() {{
\t{install_body}{docompress}
}}
"""
    return {
        **overlay_skeleton(),
        f"{category}/{gentoo_name(raw)}/{pf}.ebuild": ebuild,
    }


class EbuildBackend:
    """Renderer backend for Gentoo gpkg overlay targets."""

    format_name = "gpkg"

    def validate_recipe(
        self,
        recipe: NormalizedRecipe,
        *,
        requested_targets: tuple[str, ...],
        targets: Mapping[str, TargetSpec],
        root: Path,
    ) -> None:
        del root
        rust_version(recipe)
        if any(targets[item].format == "gpkg" for item in requested_targets):
            gentoo_category(recipe)
            gentoo_version(recipe.version)
            gentoo_name(recipe)
            gentoo_wave(recipe)
            if not gentoo_license(recipe.license):
                fail(
                    f"license {recipe.license!r} has no Gentoo mapping in GENTOO_LICENSES"
                )
            if not vendored_ebuild(recipe) and recipe.build_system not in GENTOO_BUILD_SYSTEMS:
                fail(
                    f"a gpkg target needs build_system: {' or '.join(sorted(GENTOO_BUILD_SYSTEMS))} "
                    "(the only ones the ebuild renderer supports)"
                )

    def render(
        self,
        recipe: NormalizedRecipe,
        target: TargetSpec,
        *,
        root: Path = DEFAULT_ROOT,
        targets_path: Path | None = None,
    ) -> dict[str, str]:
        return render_ebuild(recipe, target, root=root, targets_path=targets_path)


BACKEND = EbuildBackend()
