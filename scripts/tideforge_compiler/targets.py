"""Target contract loading and dependency/capability resolution."""
from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import factory_contract
import yaml

from .errors import fail

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TARGETS = DEFAULT_ROOT / "manifests" / "package-factory.yaml"
_MANIFEST_CACHE: dict[Path, tuple[int, int, dict[str, Any]]] = {}


@dataclass(frozen=True)
class TargetSpec:
    """Normalized target definition from manifests/package-factory.yaml."""

    name: str
    format: str
    architectures: tuple[str, ...]
    raw: Mapping[str, Any]

    @classmethod
    def from_mapping(cls, name: str, data: Mapping[str, Any]) -> TargetSpec:
        architectures = tuple(str(arch) for arch in (data.get("architectures") or ()))
        return cls(
            name=name,
            format=str(data.get("format") or ""),
            architectures=architectures,
            raw=MappingProxyType(dict(data)),
        )


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML file and ensure its top-level value is a mapping."""
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        fail(f"{path}: expected a mapping")
    return data


def _load_manifest(targets_path: Path | None = None) -> dict[str, Any]:
    path = (targets_path or DEFAULT_TARGETS).resolve()
    stat = path.stat()
    cached = _MANIFEST_CACHE.get(path)
    if cached is not None and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    try:
        data = factory_contract.load_contract(path).as_dict()
    except factory_contract.ContractError as error:
        fail(str(error))
        raise AssertionError("unreachable") from error
    _MANIFEST_CACHE[path] = (stat.st_mtime_ns, stat.st_size, data)
    return data


def load_targets(targets_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return raw target definitions keyed by target id."""
    return copy.deepcopy(_load_manifest(targets_path)["targets"])


def load_target_specs(targets_path: Path | None = None) -> dict[str, TargetSpec]:
    """Return typed target specifications keyed by target id."""
    raw_targets = _load_manifest(targets_path)["targets"]
    return {name: TargetSpec.from_mapping(name, data) for name, data in raw_targets.items()}


def load_dependency_catalog(targets_path: Path | None = None) -> dict[str, Any]:
    """Return the capability-to-native-package catalog from the target manifest."""
    return copy.deepcopy(_load_manifest(targets_path).get("dependency_catalog", {}))


def resolve_capabilities(
    capabilities: Sequence[str],
    target: str,
    *,
    catalog: Mapping[str, Any] | None = None,
    targets_path: Path | None = None,
) -> list[str]:
    """Resolve abstract capability names to target-native package expressions."""
    resolved_catalog = (
        catalog
        if catalog is not None
        else _load_manifest(targets_path).get("dependency_catalog", {})
    )
    packages: list[str] = []
    for capability in capabilities:
        if capability not in resolved_catalog:
            fail(f"unknown dependency capability: {capability}")
        target_packages = resolved_catalog[capability].get(target)
        if not target_packages:
            fail(f"dependency capability {capability} has no mapping for {target}")
        packages.extend(target_packages)
    return packages


def implied_capabilities(recipe: Any) -> list[str]:
    """Capabilities a recipe's build settings require without naming them.

    `build.cmake_generator: Ninja` makes ninja a build-time requirement on
    every target. Deriving it here keeps per-target lists from drifting.
    """
    if isinstance(recipe, Mapping):
        if recipe.get("build_system") != "cmake":
            return []
        return ["ninja"] if recipe.get("build", {}).get("cmake_generator") == "Ninja" else []
    if recipe.build_system != "cmake":
        return []
    return ["ninja"] if recipe.build.cmake_generator == "Ninja" else []


def deduplicate(names: Iterable[str]) -> list[str]:
    """Drop repeats while preserving first-seen order."""
    seen: set[str] = set()
    return [name for name in names if not (name in seen or seen.add(name))]


def target_dependencies(
    recipe: Any,
    target: str,
    *,
    catalog: Mapping[str, Any] | None = None,
    targets_path: Path | None = None,
) -> list[str]:
    """Resolve build-time dependencies for one target."""
    if isinstance(recipe, Mapping):
        build = recipe.get("dependencies", {}).get("build", {})
        common = list(build.get("common", []))
        capabilities = list(build.get("capabilities", [])) + implied_capabilities(recipe)
        target_list = list(build.get("targets", {}).get(target, []))
    else:
        common = list(recipe.dependencies.build_common)
        capabilities = list(recipe.dependencies.build_capabilities) + implied_capabilities(recipe)
        target_list = list(recipe.dependencies.build_targets.get(target, ()))
    return deduplicate(
        common
        + resolve_capabilities(
            capabilities, target, catalog=catalog, targets_path=targets_path
        )
        + target_list
    )


def target_runtime_dependencies(
    recipe: Any,
    target: str,
    *,
    catalog: Mapping[str, Any] | None = None,
    targets_path: Path | None = None,
) -> list[str]:
    """Resolve runtime dependencies for one target."""
    if isinstance(recipe, Mapping):
        runtime = recipe.get("dependencies", {}).get("runtime", {})
        common = list(runtime.get("common", []))
        capabilities = list(runtime.get("capabilities", []))
        target_list = list(runtime.get("targets", {}).get(target, []))
    else:
        common = list(recipe.dependencies.runtime_common)
        capabilities = list(recipe.dependencies.runtime_capabilities)
        target_list = list(recipe.dependencies.runtime_targets.get(target, ()))
    return (
        common
        + resolve_capabilities(
            capabilities, target, catalog=catalog, targets_path=targets_path
        )
        + target_list
    )
