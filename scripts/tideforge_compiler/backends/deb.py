"""Debian metadata backend for the Tideforge compiler."""
from __future__ import annotations

import hashlib
import posixpath
import re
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
    source_filename,
)
from ..targets import (
    DEFAULT_ROOT,
    TargetSpec,
    load_targets,
    target_dependencies,
    target_runtime_dependencies,
)

# target -> suite. One recipe can rebuild the same packaging on several targets:
# each publishes to its own repository, and the changelog entry names the suite
# of the target being built.
UPSTREAM_PACKAGING_SUITES = {
    "ubuntu": "resolute",
    "ubuntu-rolling": "stonking",
    "trixie": "trixie",
    "debian": "sid",
}
UPSTREAM_PACKAGING_FORMATS = {
    "3.0 (native)": "{version}+{release}",
    "3.0 (quilt)": "{version}-0{release}",
    "1.0": "{version}+{release}",
}
GITHUB_ARCHIVE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/archive/(.+)"
)


def validate_deb_packages(recipe: Mapping[str, Any] | NormalizedRecipe) -> None:
    """Validate split Debian package definitions and header/runtime relations."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    packages = raw.get("outputs", {}).get("deb", {}).get("packages", [])
    names = {package.get("name") for package in packages}
    for package in packages:
        depends = package.get("depends", [])
        if not isinstance(depends, list) or not all(isinstance(item, str) for item in depends):
            fail(
                f"outputs.deb.packages[{package.get('name')}].depends must be a list of Debian "
                "relations"
            )
        if len(packages) < 2:
            continue
        if not any(
            str(path).lstrip("/").startswith("usr/include") for path in package.get("files", [])
        ):
            continue
        declared = {relation.split("(")[0].strip() for relation in depends}
        if not declared & (names - {package.get("name")}):
            fail(
                f"outputs.deb.packages[{package.get('name')}] ships headers but depends on no "
                "sibling "
                "package: a -dev half must declare the runtime half, e.g. "
                'depends: ["<runtime-package> (= ${binary:Version})"]'
            )


def upstream_deb_packaging(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    root: Path = DEFAULT_ROOT,
) -> dict[str, Any] | None:
    """Validate a rebuild of upstream's own Debian packaging at a release tag."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    deb = raw.get("outputs", {}).get("deb", {})
    if "upstream_packaging" not in deb:
        return None
    if "native_source" in deb:
        fail("outputs.deb may declare native_source or upstream_packaging, not both")
    upstream = deb["upstream_packaging"]
    if not isinstance(upstream, dict) or not (
        {"suite", "debian_tree", "format"} <= set(upstream)
        <= {"suite", "debian_tree", "format", "snapshot", "patches", "source"}
    ):
        fail(
            "outputs.deb.upstream_packaging requires suite, debian_tree and format "
            "(and optionally snapshot, patches and source)"
        )
    if upstream["format"] not in UPSTREAM_PACKAGING_FORMATS:
        fail("upstream_packaging.format must be one of: " + ", ".join(UPSTREAM_PACKAGING_FORMATS))
    # The Debian source package upstream's debian/control names. A second recipe
    # for one upstream source (gala-trixie) cannot use its own name.
    source_name = upstream.get("source", raw["name"])
    if not isinstance(source_name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", source_name):
        fail("upstream_packaging.source must be a Debian source package name")
    all_targets = load_targets(root / "manifests" / "package-factory.yaml")
    targets = raw.get("targets")
    deb_targets = (
        [
            item
            for item in targets
            if all_targets.get(item, {}).get("format") == "deb"
        ]
        if isinstance(targets, list)
        else []
    )
    # One recipe may rebuild the same packaging on several suites; `suite` names
    # one of them, and the changelog names the suite of the target being built.
    if (
        not deb_targets
        or any(item not in UPSTREAM_PACKAGING_SUITES for item in deb_targets)
        or upstream["suite"] not in [UPSTREAM_PACKAGING_SUITES[item] for item in deb_targets]
    ):
        fail(
            "upstream Debian packaging requires known targets and one of their suites: "
            + ", ".join(f"{t} ({s})" for t, s in UPSTREAM_PACKAGING_SUITES.items())
        )
    version = str(raw["version"])
    snapshot = upstream.get("snapshot")
    if snapshot is None:
        packaged = version
        archive = f"refs/tags/{version}.tar.gz"
    else:
        if (
            not isinstance(snapshot, dict)
            or not {"base", "commit", "date"} <= set(snapshot)
            <= {"base", "commit", "date", "unreleased"}
            or not re.fullmatch(r"[0-9a-f]{40}", str(snapshot["commit"]))
            or not re.fullmatch(r"20[0-9]{6}", str(snapshot["date"]))
            or not isinstance(snapshot.get("unreleased", False), bool)
        ):
            fail("upstream_packaging.snapshot requires base, a full commit and a YYYYMMDD date")
        packaged = str(snapshot["base"])
        archive = f"{snapshot['commit']}.tar.gz"
        mark = "~" if snapshot.get("unreleased") else "+"
        if version != f"{packaged}{mark}git{snapshot['date']}.{snapshot['commit'][:7]}":
            fail(f"a snapshot version must be <base>{mark}git<date>.<first 7 of the commit>")
    if not re.fullmatch(r"[0-9][0-9A-Za-z.~]*", packaged):
        fail("upstream packaging version must be the bare upstream release version")
    release = raw.get("release")
    if not isinstance(release, str) or not re.fullmatch(r"tuna[1-9][0-9]*", release):
        fail("upstream packaging release must be tunaN")
    sources = [
        item
        for item in raw.get("sources", [])
        if not isinstance(item, dict)
        or "targets" not in item
        or set(deb_targets) & set(item["targets"])
    ]
    # Some projects tag debian/ into the release itself: debian_tree then names
    # the primary archive, and there is no packaging commit to pin.
    in_tree = upstream["debian_tree"] == source_filename(raw["source"], 0)
    primary = GITHUB_ARCHIVE.fullmatch(str(raw["source"].get("url", "")))
    if in_tree:
        if sources:
            fail("in-tree upstream packaging takes no auxiliary source")
        if primary is None or primary.group(3) != archive:
            fail("in-tree upstream packaging needs the release archive of the recipe version")
    else:
        # A single file kept as is, such as an upstream patch that
        # debian/rules applies, may come along. debian/ itself still comes
        # only from the packaging archive and the recipe's patches.
        files = [item for item in sources if item.get("extract", True) is False]
        trees = [item for item in sources if item not in files]
        if len(trees) != 1:
            fail("upstream packaging closure is exactly its packaging archive")
        if files and (
            upstream["format"] != "3.0 (native)"
            or any(
                posixpath.normpath(str(item.get("destination", "."))).split("/")[0]
                in (".", "..", "", "debian")
                for item in files
            )
        ):
            fail("an auxiliary file needs a native packaging and a destination outside debian/")
        tree = trees[0]
        if source_filename(tree, 1) != upstream["debian_tree"]:
            fail("upstream_packaging.debian_tree must name the checksum-locked packaging archive")
        if (
            tree.get("destination") != "."
            or tree.get("strip_components", 1) != 1
            or tree.get("extract", True) is not True
            or "targets" in tree
        ):
            fail(
                "upstream packaging must extract its top directory at the source root, "
                "for every target"
            )
        packaging = GITHUB_ARCHIVE.fullmatch(str(tree.get("url", "")))
        if primary is None or packaging is None or primary.groups()[:2] != packaging.groups()[:2]:
            fail("upstream source and packaging must be archives of the same GitHub repository")
        if primary.group(3) != archive:
            fail(
                "upstream source must be the release-tag archive of the recipe version, "
                "or the snapshot commit's archive"
            )
        if not re.fullmatch(r"[0-9a-f]{40}\.tar\.gz", packaging.group(3)):
            fail("upstream packaging must be pinned to a full commit, not a branch")
    patches = upstream.get("patches", [])
    if not isinstance(patches, list):
        fail("upstream_packaging.patches must be a list")
    for patch in patches:
        if not isinstance(patch, dict) or set(patch) != {"path", "sha256"}:
            fail("each upstream packaging patch requires path and sha256")
        path = Path(str(patch["path"]))
        if (
            path.is_absolute()
            or ".." in path.parts
            or path.parent != Path("packages") / raw["name"] / "patches"
            or not path.name.endswith(".patch")
            or not (root / path).is_file()
        ):
            fail("an upstream packaging patch must be a .patch in this recipe's patches directory")
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != patch["sha256"]:
            fail("upstream packaging patch checksum mismatch")
    return {
        **upstream,
        "source": source_name,
        "packaged": packaged,
        "patches": patches,
        "in_tree": in_tree,
        "version": UPSTREAM_PACKAGING_FORMATS[upstream["format"]].format(
            version=version, release=release
        ),
    }


def native_deb_source(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    root: Path = DEFAULT_ROOT,
) -> dict[str, Any] | None:
    """Validate the owned Ubuntu source-package contract before any assembly."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    deb = raw.get("outputs", {}).get("deb", {})
    if "native_source" not in deb:
        return None
    native = deb["native_source"]
    if not isinstance(native, dict) or not (
        {"version", "suite", "dsc", "debian_tar"} <= set(native)
        <= {"version", "suite", "dsc", "debian_tar", "patch", "nocheck"}
    ):
        fail("outputs.deb.native_source requires version, suite, dsc and debian_tar")
    if not isinstance(native.get("nocheck", False), bool):
        fail("native source nocheck must be a boolean")
    if raw.get("targets") != ["ubuntu"] or native["suite"] != "resolute":
        fail("native Debian source packaging requires the Ubuntu Resolute target")
    upstream = str(raw["version"])
    version = native["version"]
    release = raw.get("release")
    if not isinstance(version, str) or not re.fullmatch(
        re.escape(upstream) + r"-[0-9A-Za-z.+~]+", version
    ):
        fail(
            "native source version must name the recipe's exact upstream version "
            "and Debian revision"
        )
    if not isinstance(release, str) or not re.fullmatch(
        re.escape(version.split("-", 1)[1]) + r"\+tuna[1-9][0-9]*", release
    ):
        fail(
            "native source release must append a positive +tunaN revision "
            "to the original Debian revision"
        )
    expected = {
        "dsc": f"{raw['name']}_{version}.dsc",
        "debian_tar": f"{raw['name']}_{version}.debian.tar.xz",
    }
    extras = {
        source_filename(source, index): source
        for index, source in enumerate(raw.get("sources", []), 1)
    }
    if len(raw.get("sources", [])) != 2 or len(extras) != 2:
        fail("native source closure requires exactly its Debian archive and signed dsc")
    if source_filename(raw["source"], 0) != f"{raw['name']}_{upstream}.orig.tar.xz":
        fail("native source primary archive must retain its original Debian filename")
    for key, filename in expected.items():
        if native[key] != filename or filename not in extras:
            fail(f"native source {key} must reference its checksum-locked auxiliary source")
    packaging = extras[expected["debian_tar"]]
    descriptor = extras[expected["dsc"]]
    if (
        packaging.get("destination") != "."
        or packaging.get("strip_components", 1) != 0
        or packaging.get("extract", True) is not True
    ):
        fail("native Debian packaging must extract unchanged at the source root")
    if (
        descriptor.get("extract", True) is not False
        or descriptor.get("destination") != f".tuna-source/{expected['dsc']}"
    ):
        fail("native source dsc must be retained under .tuna-source without extraction")
    if any("targets" in source for source in raw.get("sources", [])):
        fail("native source closure may not filter auxiliary sources by target")
    if "patch" in native:
        patch = native["patch"]
        if not isinstance(patch, dict) or set(patch) != {"path", "sha256"}:
            fail("native source patch requires path and sha256")
        path = Path(str(patch["path"]))
        if (
            path.is_absolute()
            or ".." in path.parts
            or path.parent != Path("packages") / raw["name"] / "patches"
        ):
            fail("native source patch must belong to this owned recipe's patches directory")
        if not path.name.endswith(".patch") or not (root / path).is_file():
            fail("native source patch must be a maintained .patch file")
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != patch["sha256"]:
            fail("native source patch checksum mismatch")
    return native


def render_deb(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    target: str | TargetSpec,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
) -> dict[str, str]:
    """Render Debian packaging files for the given recipe and target."""
    target_name = target.name if isinstance(target, TargetSpec) else target
    model = ensure_model(recipe).for_target(target_name, targets_path=targets_path)
    raw = model.raw
    native = native_deb_source(model, root=root)
    if native is not None:
        entries = "  * Rebuild the checksum-locked upstream source package for Ubuntu Resolute."
        rendered = {}
        if "patch" in native:
            patch = root / native["patch"]["path"]
            text = patch.read_text()
            rendered[f"debian/patches/{patch.name}"] = text
            subject = re.search(r"^Subject:(?: \[PATCH[^\]]*\])? *(\S.*)$", text, re.MULTILINE)
            entries = f"  * {subject.group(1) if subject else 'Apply ' + patch.name}"
        rendered["native-changelog"] = (
            f"{raw['name']} ({raw['version']}-{raw['release']}) "
            f"{native['suite']}; urgency=medium\n\n"
            f"{entries}\n\n"
            " -- TunaOS Package Factory <packages@tunaos.org>  "
            "Sat, 31 Oct 2026 00:00:00 +0000\n\n"
        )
        return rendered
    upstream = upstream_deb_packaging(model, root=root)
    if upstream is not None:
        suite = UPSTREAM_PACKAGING_SUITES[target_name]
        distro = "Ubuntu" if target_name.startswith("ubuntu") else "Debian"
        entry = [
            f"  * Rebuild upstream {raw['version']} with upstream's own packaging",
            f"    for {distro} {suite} (tunaOS#5433).",
        ]
        if "snapshot" in upstream:
            entry.append(f"  * Snapshot of upstream commit {upstream['snapshot']['commit']}.")
        return {
            "native-changelog": (
                f"{upstream['source']} ({upstream['version']}) {suite}; urgency=medium\n\n"
                + "\n".join(entry)
                + "\n\n"
                " -- TunaOS Package Factory <packages@tunaos.org>  "
                "Fri, 04 Dec 2026 00:00:00 +0000\n\n"
            ),
        }
    build_deps = ", ".join(
        dependency
        for dependency in target_dependencies(model, target_name, targets_path=targets_path)
        if dependency.split("(")[0].strip() != "debhelper-compat"
    )
    deb_output = raw.get("outputs", {}).get("deb", {})
    binary_packages = deb_output.get(
        "packages",
        [
            {
                "name": raw["name"],
                "summary": raw["summary"],
                "description": raw["description"],
                "files": raw["files"]["common"],
            }
        ],
    )
    staged_split = model.build_system == "custom" and len(binary_packages) > 1
    install_root = "debian/tmp" if staged_split else f"debian/{raw['name']}"
    recipe_runtime_dependencies = target_runtime_dependencies(
        model, target_name, targets_path=targets_path
    )
    provides_field = "".join(f"Provides: {provided}\n" for provided in provides_entries(model))
    step_scripts: dict[str, str] = {}
    package_stanzas = "\n".join(
        f"""Package: {package['name']}
Architecture: any
Depends: {', '.join(['${shlibs:Depends}', '${misc:Depends}', *recipe_runtime_dependencies, *package.get('depends', [])])}
{provides_field}Description: {package.get('summary', raw['summary'])}
 {package.get('description', raw['description'])}
"""
        for package in binary_packages
    )
    control = f"""Source: {raw['name']}
Section: misc
Priority: optional
Maintainer: TunaOS Package Factory <packages@tunaos.org>
Build-Depends: debhelper-compat (= 13){', ' if build_deps else ''}{build_deps}
Standards-Version: 4.7.0
Rules-Requires-Root: no

{package_stanzas}
"""
    buildsystem = {
        "meson": "meson",
        "autotools": "autoconf",
        "cmake": "cmake",
        "python": "pybuild",
    }.get(model.build_system)
    if model.build_system == "cmake" and cmake_generator(model):
        buildsystem = "cmake+ninja"
    if model.build_system == "cargo":
        workdir, cargo_package, binary = cargo_options(model)
        selector = f" --package {cargo_package}" if cargo_package else ""
        environment = " ".join(
            filter(None, [build_environment(model), "CARGO_PROFILE_RELEASE_DEBUG=1"])
        )
        prelude = "\n".join(filter(None, [prepare_commands(model), cargo_config_commands(model)]))
        prelude = "\n".join(f"\t{command}" for command in prelude.splitlines())
        if prelude:
            prelude += "\n"
        rules = (
            "#!/usr/bin/make -f\n\n%:\n\tdh $@\n\n"
            "# dh_clean deletes *.orig as patch cruft, which strips Cargo.toml.orig out\n"
            "# of every vendored crate and breaks cargo checksum verification. This\n"
            "# override MUST NOT be the last target in the file: render_deb appends the\n"
            "# recipe's install.files commands onto whatever target comes last, and when\n"
            "# #207 put this at the end, niri and kairpods installed their session files\n"
            "# at CLEAN time and shipped binary-only debs (run 30698387751).\noverride_dh_clean:\n"
            "\tdh_clean -Xvendor/\n\n"
            "# dh_auto_clean auto-detects UPSTREAM build systems: cosmic-comp ships a\n"
            "# Makefile whose clean target deletes .cargo/ and vendor/, so the first\n"
            "# staged deb build lost its offline-source config between assembly and\n"
            "# cargo (run 30714289211; reproduced in a container -- rules clean left\n"
            "# .cargo GONE). Every deb build starts from a freshly assembled tree;\n"
            "# upstream clean targets must never run.\noverride_dh_auto_clean:\n\t:\n\n"
            f"override_dh_auto_build:\n\tcd {workdir} && :\n"
            f"{prelude}\tcd {workdir} && {environment} cargo build "
            f"--release{cargo_lock_flag(model)}{cargo_build_flags(model)}{selector}\n\n"
            f"override_dh_auto_install:\n\tinstall -Dm0755 {workdir}/target/release/{binary} "
            f"debian/{raw['name']}/usr/bin/{binary}\n\noverride_dh_dwz:\n\t:\n"
        )
    elif model.build_system == "custom":
        build = custom_build_script(model, target=target_name)
        script_root = f'"$PWD"/{install_root}' if staged_split else install_root
        install = custom_commands(model, "install", script_root, target_name)
        step_scripts = {
            "debian/tideforge-build.sh": f"set -e\n{build}\n",
            "debian/tideforge-install.sh": f"set -e\n{install}\n",
        }
        rules = (
            "#!/usr/bin/make -f\n\n%:\n\tdh $@ --buildsystem=none\n\n"
            "# dh_clean deletes *.orig as patch cruft, which strips Cargo.toml.orig out\n"
            "# of every vendored crate and breaks cargo checksum verification. This\n"
            "# override MUST NOT be the last target in the file: render_deb appends the\n"
            "# recipe's install.files commands onto whatever target comes last, and when\n"
            "# #207 put this at the end, niri and kairpods installed their session files\n"
            "# at CLEAN time and shipped binary-only debs (run 30698387751).\noverride_dh_clean:\n"
            "\tdh_clean -Xvendor/\n\n"
            "# dh_auto_clean auto-detects UPSTREAM build systems: cosmic-comp ships a\n"
            "# Makefile whose clean target deletes .cargo/ and vendor/, so the first\n"
            "# staged deb build lost its offline-source config between assembly and\n"
            "# cargo (run 30714289211; reproduced in a container -- rules clean left\n"
            "# .cargo GONE). Every deb build starts from a freshly assembled tree;\n"
            "# upstream clean targets must never run.\noverride_dh_auto_clean:\n\t:\n\n"
            "override_dh_auto_build:\n\tsh debian/tideforge-build.sh\n\noverride_dh_auto_install:\n"
            "\tsh debian/tideforge-install.sh\n"
        )
    elif model.build_system == "go":
        workdir = build_option(model, "working_directory", ".")
        binary = build_option(model, "binary", raw["name"])
        package = build_option(model, "go_package", ".")
        prepare = prepare_commands(model)
        prelude = "\n".join(f"\t{command}" for command in prepare.splitlines())
        if prelude:
            prelude += "\n"
        # A versioned toolchain (golang-1.26-go) installs no /usr/bin/go.
        toolchain = "".join(
            f"export PATH := /usr/lib/go-{match[1]}/bin:$(PATH)\n\n"
            for dependency in target_dependencies(model, target_name, targets_path=targets_path)
            if (match := re.fullmatch(r"golang-(\d+\.\d+)-go", dependency))
        )
        rules = (
            f"#!/usr/bin/make -f\n\n{toolchain}%:\n\tdh $@\n\noverride_dh_auto_build:\n"
            f"{prelude}\tcd {workdir} && "
            f"{with_build_environment(model, go_build_command(model, binary, package))}\n\n"
            "override_dh_auto_install:\n"
            f"\tinstall -Dm0755 {workdir}/{binary} debian/{raw['name']}/usr/bin/{binary}\n\n"
            "override_dh_dwz:\n\t:\n"
        )
    elif model.build_system == "data":
        rules = (
            "#!/usr/bin/make -f\n\n%:\n\tdh $@ --buildsystem=none\n\noverride_dh_auto_build:\n\t:\n"
            "\noverride_dh_auto_install:\n\t:\n"
        )
    else:
        cmake_configure_options = (
            [cmake_options(model)]
            if buildsystem == "cmake+ninja"
            else [cmake_generator(model), cmake_options(model)]
        )
        options = (
            " ".join(filter(None, cmake_configure_options))
            if model.build_system == "cmake"
            else meson_options(model)
            if model.build_system == "meson"
            else ""
        )
        if options:
            configure = f"\noverride_dh_auto_configure:\n\tdh_auto_configure -- {options}\n"
        elif model.build_system == "autotools" and autoreconf_enabled(model):
            configure = (
                "\noverride_dh_auto_configure:\n\tautoreconf -fi\n"
                f"\tdh_auto_configure -- {configure_options(model)}\n"
            )
        elif model.build_system == "autotools" and configure_options(model):
            configure = (
                "\noverride_dh_auto_configure:\n"
                f"\tdh_auto_configure -- {configure_options(model)}\n"
            )
        else:
            configure = ""
        exports = environment_exports(model, syntax=ShellSyntax.MAKE_ASSIGNMENT)
        preamble = f"{exports}\n\n" if exports else ""
        rules = (
            f"#!/usr/bin/make -f\n\n{preamble}%:\n\tdh $@ --buildsystem={buildsystem}\n{configure}"
        )
    extra_install = "\n".join(
        filter(
            None,
            [
                install_commands(model, install_root, syntax=ShellSyntax.MAKE_RECIPE),
                install_directories(model, install_root, syntax=ShellSyntax.MAKE_RECIPE),
            ],
        )
    )
    if extra_install:
        rules = rules.rstrip() + "\n\t" + extra_install.replace("\n", "\n\t") + "\n"
    if model.build_system in {"meson", "cmake", "autotools", "python"}:
        rules = rules.rstrip() + "\n\noverride_dh_auto_test:\n\t:\n"
    if model.build_system == "autotools":
        rules = (
            rules.rstrip()
            + "\n\nexecute_after_dh_auto_install:\n\tfind debian -name '*.la' -delete\n"
        )
    changelog = (
        f"{raw['name']} ({raw['version']}-{raw.get('release', 1)}) {target_name}; "
        "urgency=medium\n\n  * Generated from package.yaml.\n\n"
        " -- TunaOS Package Factory <packages@tunaos.org>  Thu, 01 Jan 1970 00:00:00 +0000\n"
    )
    copyright_file = f"""Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: {raw['name']}
Source: {raw['source']['url']}

Files: *
Copyright: the {raw['name']} upstream authors
License: {raw['license']}
 See the upstream source distribution for the full license text.
"""
    rendered = {
        "debian/control": control,
        "debian/rules": rules,
        "debian/changelog": changelog,
        "debian/copyright": copyright_file,
        "debian/source/format": "3.0 (quilt)\n",
        **step_scripts,
    }
    direct_install = not staged_split and (
        model.build_system in {"cargo", "go", "data", "custom", "python"}
        or bool(raw.get("install"))
        or len(binary_packages) == 1
    )
    if not direct_install:
        for package in binary_packages:
            rendered[f"debian/{package['name']}.install"] = (
                "\n".join(package.get("files", raw["files"]["common"])) + "\n"
            )
    return rendered


class DebBackend:
    """Renderer backend for Debian/Ubuntu targets."""

    format_name = "deb"

    def validate_recipe(
        self,
        recipe: NormalizedRecipe,
        *,
        requested_targets: tuple[str, ...],
        targets: Mapping[str, TargetSpec],
        root: Path,
    ) -> None:
        validate_deb_packages(recipe)
        native_deb_source(recipe, root=root)
        upstream_deb_packaging(recipe, root=root)

    def render(
        self,
        recipe: NormalizedRecipe,
        target: TargetSpec,
        *,
        root: Path = DEFAULT_ROOT,
        targets_path: Path | None = None,
    ) -> dict[str, str]:
        return render_deb(recipe, target, root=root, targets_path=targets_path)


BACKEND = DebBackend()
