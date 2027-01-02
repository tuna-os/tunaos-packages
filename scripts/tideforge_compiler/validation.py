"""Format-neutral recipe validation plus backend validation dispatch."""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import artifact_contract
import factory_contract

from .commands import (
    autoreconf_enabled,
    build_environment,
    cargo_build_flags,
    cargo_config_commands,
    cargo_lock_flag,
    cmake_generator,
    cmake_options,
    configure_options,
    custom_commands,
    debug_package_enabled,
    go_module_mode,
    go_options,
    meson_options,
    prepare_commands,
    target_custom_commands,
)
from .errors import fail
from .model import (
    DIST_GIT_RAW_REF,
    RECIPE_VERSION,
    VALID_BUILD_SYSTEMS,
    NormalizedRecipe,
    ensure_model,
    source_entries,
    source_filename,
    target_recipe,
)
from .renderer import BACKENDS, RendererBackend
from .targets import (
    DEFAULT_ROOT,
    load_dependency_catalog,
    load_target_specs,
    load_yaml,
    resolve_capabilities,
)


def validate_source(source: Any, *, auxiliary: bool) -> None:
    """Validate one primary or auxiliary source entry."""
    if not isinstance(source, dict) or not source.get("url", "").startswith("https://"):
        fail("source.url must use HTTPS")
    if not re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256", ""))):
        fail("source.sha256 must be a 64-character lowercase SHA-256")
    ref = DIST_GIT_RAW_REF.match(source["url"])
    if ref and not re.fullmatch(r"[0-9a-f]{40}", ref.group(1)):
        fail(f"dist-git source.url must pin a commit, not the mutable ref {ref.group(1)!r}")
    source_filename(source, 0)
    if auxiliary:
        destination = source.get("destination")
        if (
            not isinstance(destination, str)
            or not destination
            or destination.startswith("/")
            or ".." in Path(destination).parts
        ):
            fail("auxiliary sources require a relative destination")
        extract = source.get("extract", True)
        if not isinstance(extract, bool):
            fail("auxiliary source.extract must be a boolean")
        strip_components = source.get("strip_components", 1)
        if not isinstance(strip_components, int) or strip_components < 0:
            fail("auxiliary source.strip_components must be a non-negative integer")
        targets = source.get("targets", ["any"])
        if (
            not isinstance(targets, list)
            or not targets
            or not all(isinstance(item, str) and item for item in targets)
        ):
            fail("auxiliary source.targets must be a non-empty list of targets")


def validate_verify(recipe: Mapping[str, Any]) -> None:
    """Schema-check the `verify` block."""
    block = recipe.get("verify")
    if block is None:
        return
    if not isinstance(block, dict):
        fail("verify must be a mapping")
    unknown = set(block) - {"smoke", "install_name", "targets", "artifact"}
    if unknown:
        fail(f"unknown verify key(s): {sorted(unknown)}")
    if "artifact" in block:
        try:
            artifact_contract.validate_contract(block["artifact"])
        except artifact_contract.ContractError as error:
            fail(str(error))
    if not isinstance(block.get("smoke", ""), str) or not block.get("smoke", "").strip():
        fail("verify.smoke must be a non-empty string")
    if "install_name" in block and not isinstance(block["install_name"], str):
        fail("verify.install_name must be a string")
    overrides = block.get("targets", {})
    if not isinstance(overrides, dict):
        fail("verify.targets must be a mapping of target to overrides")
    for name, override in overrides.items():
        if name not in recipe["targets"]:
            fail(f"verify.targets names {name!r}, which the recipe does not enable")
        if not isinstance(override, dict):
            fail(f"verify.targets.{name} must be a mapping")
        unknown = set(override) - {
            "smoke",
            "smoke_append",
            "install_name",
            "deferred_runtime_dependencies",
        }
        if unknown:
            fail(f"unknown verify.targets.{name} key(s): {sorted(unknown)}")
        if "smoke_append" in override and (
            not isinstance(override["smoke_append"], str)
            or not override["smoke_append"].strip()
            or "smoke" in override
        ):
            fail(
                f"verify.targets.{name}.smoke_append must be a non-empty string "
                "and cannot be combined with smoke"
            )
        deferred = override.get("deferred_runtime_dependencies")
        if deferred is not None:
            if (
                not isinstance(deferred, list)
                or not deferred
                or not all(
                    isinstance(item, str)
                    and re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", item)
                    for item in deferred
                )
            ):
                fail(
                    f"verify.targets.{name}.deferred_runtime_dependencies "
                    "must be a non-empty list of package names"
                )
            runtime = (
                (recipe.get("dependencies") or {})
                .get("runtime", {})
                .get("targets", {})
                .get(name, [])
            )
            runtime_names = {str(item).split()[0] for item in runtime}
            if not set(deferred) <= runtime_names:
                fail(
                    f"verify.targets.{name}.deferred_runtime_dependencies must "
                    "name dependencies from dependencies.runtime.targets"
                )


def cell_peers(
    recipe: Mapping[str, Any] | NormalizedRecipe, target: str | None = None
) -> list[str]:
    """`ci.peers`: sibling recipes that this recipe's cell builds before its own.

    A cell resolves other recipes from the published index only, so recipes
    that must move together could neither pass before publication nor be
    published before they pass. The cell builds each peer first and resolves
    against it. The peer stays evidence: only the peer's own cell ships it.

    A list applies to every target. A mapping of target to list applies per
    target, for a peer that only one of them builds (gala-trixie).
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    peers = (raw.get("ci") or {}).get("peers", [])
    if isinstance(peers, Mapping):
        if not set(peers) <= set(raw["targets"]):
            fail("ci.peers names a target the recipe does not enable")
        if target is None:
            for item in peers:
                cell_peers(raw, item)
            return []
        peers = peers.get(target, [])
    if not isinstance(peers, list) or not all(
        isinstance(item, str) and re.fullmatch(r"[a-z0-9][a-z0-9+._-]*", item) for item in peers
    ):
        fail("ci.peers must be a list of recipe names")
    if len(set(peers)) != len(peers):
        fail("ci.peers must not repeat recipes")
    if raw["name"] in peers:
        fail("ci.peers must not list the recipe itself")
    return peers


def cell_alma_candidate(recipe: Mapping[str, Any] | NormalizedRecipe) -> bool:
    """`ci.alma_candidate`: build this recipe's runtime siblings for Alma's install check.

    Alma has no published index, so its cells cannot resolve another factory
    package. The cell builds those siblings into a repository signed for that
    run only (scripts/build-alma-cell-candidate.sh). It is opt-in, because the
    siblings of a desktop session take hours to build.
    """
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    wanted = (raw.get("ci") or {}).get("alma_candidate", False)
    if not isinstance(wanted, bool):
        fail("ci.alma_candidate must be true or false")
    if wanted and not {"alma10", "alma10-kitten"} & set(raw["targets"]):
        fail("ci.alma_candidate needs an Alma target")
    return wanted


def cell_peer_recipes(recipe_path: Path, target: str) -> list[Path]:
    """Each peer's `packages/<name>/package.yaml`, in the declared build order.

    A peer may have peers of its own only if this recipe lists all of them
    before it: the cell installs exactly the listed builds.
    """
    paths = []
    names = cell_peers(load_yaml(recipe_path), target)
    for index, name in enumerate(names):
        path = recipe_path.parent.parent / name / "package.yaml"
        if not path.is_file():
            fail(f"ci.peers names {name}, but {path} does not exist")
        peer = load_yaml(path)
        if target not in peer["targets"]:
            fail(f"ci.peers names {name}, which does not enable target {target}")
        unlisted = [item for item in cell_peers(peer, target) if item not in names[:index]]
        if unlisted:
            fail(f"ci.peers must list {', '.join(unlisted)} before {name}, which needs it")
        paths.append(path)
    return paths


def validate_common(
    recipe: Mapping[str, Any],
    target: str | None = None,
    *,
    targets_path: Path | None = None,
) -> NormalizedRecipe:
    """Validate format-neutral recipe fields and return the normalized recipe model."""
    if recipe.get("schema") != 1:
        fail("schema must be 1")
    for field in (
        "name",
        "version",
        "summary",
        "description",
        "license",
        "source",
        "build_system",
        "files",
        "targets",
    ):
        if not recipe.get(field):
            fail(f"{field} is required")
    if not re.fullmatch(r"[a-z0-9][a-z0-9+._-]*", str(recipe["name"])):
        fail("name must be a lowercase package identifier")
    if not RECIPE_VERSION.fullmatch(str(recipe["version"])):
        fail(
            "version must be digits/letters/./+, with an optional ~<letter>... prerelease suffix"
        )
    for index, source in enumerate(source_entries(recipe)):
        validate_source(source, auxiliary=index > 0)
    if recipe["build_system"] not in VALID_BUILD_SYSTEMS:
        fail(f"build_system must be one of {sorted(VALID_BUILD_SYSTEMS)}")
    if recipe["build_system"] == "cmake":
        cmake_options(recipe)
        cmake_generator(recipe)
    if recipe["build_system"] == "meson":
        meson_options(recipe)
    if recipe["build_system"] == "cargo":
        cargo_lock_flag(recipe)
        cargo_build_flags(recipe)
        cargo_config_commands(recipe)
    if recipe["build_system"] == "go":
        go_options(recipe)
        go_module_mode(recipe)
    target_custom_commands(recipe, "build")
    target_custom_commands(recipe, "install")
    if recipe["build_system"] == "custom":
        custom_commands(recipe, "build")
        custom_commands(recipe, "install", "{destdir}")
        cargo_config_commands(recipe)
    prepare_commands(recipe)
    build_environment(recipe)
    target_recipe(recipe, target, targets_path=targets_path)
    validate_verify(recipe)
    debug_package_enabled(recipe)
    autoreconf_enabled(recipe)
    configure_options(recipe)
    targets = load_target_specs(targets_path)
    requested = recipe["targets"]
    if not isinstance(requested, list) or not requested:
        fail("targets must be a non-empty list")
    cell_alma_candidate(recipe)
    cell_peers(recipe)
    for item in requested:
        if item not in targets:
            fail(f"unknown target: {item}")
        # The other cells do not read peers: ignoring the key would look like
        # an unexplained missing dependency.
        ignored = targets[item].format != "deb" and item != "opensuse-tumbleweed"
        if ignored and cell_peers(recipe, item):
            fail(f"ci.peers is not supported on target {item}")
        try:
            factory_contract.recipe_architectures(recipe, item, dict(targets[item].raw))
        except factory_contract.ContractError as error:
            fail(str(error))
    if target and target not in requested:
        fail(f"recipe does not enable target: {target}")
    by_target = recipe["files"].get("targets", {})
    if not isinstance(by_target, dict) or not all(
        isinstance(paths, list) and paths and all(isinstance(path, str) for path in paths)
        for paths in by_target.values()
    ):
        fail("files.targets must map targets to non-empty lists of installed paths")
    if set(by_target) - set(requested):
        fail(f"files.targets names {sorted(set(by_target) - set(requested))} the recipe does not enable")
    for source in source_entries(recipe)[1:]:
        unknown_targets = sorted(set(source.get("targets", [])) - set(requested))
        if unknown_targets:
            fail(
                f"auxiliary source {source_filename(source, 0)} names target(s) "
                f"{unknown_targets} the recipe does not enable"
            )
    catalog = load_dependency_catalog(targets_path)
    for dependency_kind in ("build", "runtime"):
        dependency_data = recipe.get("dependencies", {}).get(dependency_kind, {})
        capabilities = dependency_data.get("capabilities", [])
        if not isinstance(capabilities, list) or not all(
            isinstance(item, str) for item in capabilities
        ):
            fail(
                f"dependencies.{dependency_kind}.capabilities must be a list of capability names"
            )
        for requested_target in requested:
            resolve_capabilities(capabilities, requested_target, catalog=catalog)
    if not recipe["files"].get("common"):
        fail("files.common must list installed paths")
    for item in recipe.get("install", {}).get("files", []) + recipe.get("install", {}).get(
        "directories", []
    ):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("source"), str)
            or not isinstance(item.get("destination"), str)
        ):
            fail("install.files entries need source and destination")
        if (
            item["source"].startswith("/")
            or item["destination"].startswith("/")
            or ".." in Path(item["source"]).parts
            or ".." in Path(item["destination"]).parts
        ):
            fail("install.files paths must stay relative")
    for item in recipe.get("install", {}).get("generated_files", []):
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("destination"), str)
            or not isinstance(item.get("content"), str)
        ):
            fail("install.generated_files entries need destination and content")
        if item["destination"].startswith("/") or ".." in Path(item["destination"]).parts:
            fail("install.generated_files destinations must stay relative")
    return ensure_model(recipe)


def validate(
    recipe: Mapping[str, Any],
    target: str | None = None,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
    backends: Mapping[str, RendererBackend] = BACKENDS,
) -> NormalizedRecipe:
    """Validate format-neutral recipe policy and all backend contracts."""
    model = validate_common(recipe, target, targets_path=targets_path)
    targets = load_target_specs(targets_path)
    for backend in backends.values():
        backend.validate_recipe(
            model,
            requested_targets=model.targets,
            targets=targets,
            root=root,
        )
    return model
