#!/usr/bin/env python3
"""Emit the one package-factory matrix from recipes and native queue data."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import pathlib
import re
import subprocess
import sys
from typing import Any

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_chain_inputs  # noqa: E402  (needs the path above)
import consumer_contract
import factory_contract  # noqa: E402  (needs the path above)

RECIPE_CHANGE = re.compile(r"^packages/([^/]+)/")
COMMON_INPUTS = {
    ".github/workflows/package-factory.yml",
    ".github/workflows/package-factory-cell.yml",
    ".github/actions/tideforge-action-cache/action.yml",
    "scripts/run-package-factory-cell.sh",
    "scripts/verify-package-factory-cell.sh",
    "scripts/add-cell-peer-repo.sh",
    "scripts/tideforge-action-cache.py",
    "scripts/tideforge.py",
    "scripts/factory_contract.py",
    "scripts/target_platform.py",
    "scripts/run-alma-rpm.sh",
    "scripts/build-alma-cell-candidate.sh",
    "scripts/alma-cell-candidate.py",
    "scripts/alma-compiler-policy.sh",
    "scripts/factory-batches.py",
    "scripts/plan-package-factory.py",
}
# Only scripts a build cell runs. arch-verify-published.sh is absent on purpose:
# nothing but publish-tideforge-arch.yml runs it, against the served repository.
FORMAT_INPUTS = {
    "scripts/assemble-deb-source-tree.py": {"deb"},
    "scripts/enable-deb-backports.sh": {"deb"},
    "scripts/arch-clean-install.sh": {"pkg.tar.zst"},
    "scripts/arch-native-policy.sh": {"pkg.tar.zst"},
    "scripts/gentoo-build-cell.sh": {"gpkg"},
    "scripts/normalize-gpkg.py": {"gpkg"},
    "scripts/gentoo-clean-install.sh": {"gpkg"},
    "scripts/tideforge_compiler/backends/rpm.py": {"rpm"},
    "scripts/tideforge_compiler/backends/deb.py": {"deb"},
    "scripts/tideforge_compiler/backends/pkgbuild.py": {"pkg.tar.zst"},
    "scripts/tideforge_compiler/backends/ebuild.py": {"gpkg"},
    "scripts/gentoo-files-check.sh": {"gpkg"},
    "scripts/gh-annotate.sh": {"gpkg"},
}
TIDEFORGE_COMMON_MODULE = re.compile(
    r"^scripts/tideforge_compiler/(?:[^/]+\.py|backends/__init__\.py)$"
)
TIDEFORGE_BACKENDS = "scripts/tideforge_compiler/backends/"
NATIVE_INPUTS = build_chain_inputs.COMMON_INPUTS | build_chain_inputs.ALMA_INPUTS
DISTGIT_INPUTS = build_chain_inputs.DISTGIT_INPUTS
DEPENDENCY_TREE_CHANGE = re.compile(r"^manifests/dependency-trees/[^/]+\.ya?ml$")
# Families whose pull requests build the canary tiers plus the changed packages
# instead of the chain (#1520): 767 packages took most of a day per change.
PACKAGE_BOUNDED_FAMILIES = {"hummingbird-desktops"}
TARGET_QUEUE_CHANGE = re.compile(r"^manifests/target-queues/[^/]+\.ya?ml$")


def touches_native_inputs(changed: set[str]) -> bool:
    # build-chain.sh sources its backends from scripts/lib/build-chain/; a module
    # edit changes the native build exactly as an edit to build-chain.sh does.
    return build_chain_inputs.touches_build_chain(changed)


def load_yaml(path: pathlib.Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a mapping")
    return value
def native_manifest_packages(
    root: pathlib.Path, manifest: str
) -> list[tuple[str, bool, str]]:
    """(package path, build_tool, tier name) for every package in the manifest."""
    data = load_yaml(root / manifest)
    packages = []
    for tier in data.get("tiers") or []:
        if not isinstance(tier, dict):
            continue
        for package in tier.get("packages") or []:
            if not isinstance(package, dict):
                continue
            path = package.get("path")
            if isinstance(path, str) and path:
                packages.append(
                    (path.rstrip("/"), bool(package.get("build_tool")), str(tier.get("name") or ""))
                )
    return packages


def owned_native_sources(
    root: pathlib.Path, cell: dict[str, Any], changed: set[str]
) -> list[tuple[str, bool, str]]:
    packages = native_manifest_packages(root, str(cell["manifest"]))
    owned = []
    for path in changed:
        for package_path, build_tool, tier in packages:
            if path == package_path or path.startswith(f"{package_path}/"):
                owned.append((path, build_tool, tier))
                break
    return owned


def runner_for(architecture: str) -> str:
    return "ubuntu-24.04-arm" if architecture in {"aarch64", "arm64"} else "ubuntu-24.04"


def tideforge_cells(root: pathlib.Path) -> list[dict[str, Any]]:
    factory = factory_contract.load_contract(root / "manifests/package-factory.yaml")
    cells = []
    for recipe_path in sorted((root / "packages").glob("*/package.yaml")):
        if recipe_path.parent.name.startswith("_"):
            continue
        recipe = load_yaml(recipe_path)
        package = str(recipe.get("name") or recipe_path.parent.name)
        dependencies = recipe.get("dependencies") or {}
        capabilities = sorted(
            {
                str(capability)
                for phase in ("build", "runtime")
                for capability in ((dependencies.get(phase) or {}).get("capabilities") or [])
            }
        )
        for target_id in recipe.get("targets") or []:
            target_contract = factory.targets.get(target_id)
            if target_contract is None:
                raise ValueError(f"{recipe_path}: unknown target {target_id}")
            build = target_contract.build
            package_format = build.format
            if not package_format:
                raise ValueError(f"{recipe_path}: incomplete target contract {target_id}")
            architectures = factory_contract.recipe_architectures(recipe, target_id, build)
            for architecture in architectures:
                context = build.context_for(str(architecture))
                image = context["image"]
                cells.append(
                    {
                        "id": factory_contract.tideforge_cell_id(package, target_id, architecture),
                        "engine": "tideforge",
                        "package": package,
                        "recipe": recipe_path.relative_to(root).as_posix(),
                        "target": target_id,
                        "format": package_format,
                        "architecture": architecture,
                        **context,
                        "verify_image": image,
                        "runner": runner_for(str(architecture)),
                        "source_paths": [recipe_path.parent.relative_to(root).as_posix() + "/"],
                        "manifest": "",
                        "mock_config": "",
                        "family": "tideforge",
                        "r2_path": target_contract.publication.r2_path,
                        "tiers": "",
                        "canary_tiers": "",
                        "capabilities": capabilities,
                        "track": "stable",
                        "series": str(recipe.get("version") or ""),
                        "dependency_tree": "",
                        "target_queue": "",
                        "canary": bool((recipe.get("ci") or {}).get("canary", False)),
                        "uses_distgit": False,
                    }
                )
    return cells


def native_cells(root: pathlib.Path) -> list[dict[str, Any]]:
    registry = load_yaml(root / "manifests/package-builds.yaml")
    factory: factory_contract.FactoryContract | None = None
    cells = []
    for raw in registry.get("native_builds") or []:
        if not isinstance(raw, dict):
            raise ValueError("native build entries must be mappings")
        cell = dict(raw)
        if cell.get("enabled", True) is False:
            continue
        cell.pop("enabled", None)
        required = {"id", "target", "architecture", "image", "manifest", "mock_config", "source_paths"}
        missing = sorted(required - cell.keys())
        if missing:
            raise ValueError(f"native build {cell.get('id', '<unknown>')} misses {missing}")
        if cell["target"] in {"alma10", "alma10-kitten"}:
            if factory is None:
                factory = factory_contract.load_contract(root / "manifests/package-factory.yaml")
            context = factory.target(cell["target"]).verification.context_for(cell["architecture"])
            if any(cell.get(key) != value for key, value in (
                ("verify_image", context["image"]), ("platform", context["platform"]),
                ("cpu_baseline", context["cpu_baseline"]),
            )):
                raise ValueError(f"native Alma build {cell['id']} has incompatible verification context")
            family, name, architecture = cell["family"], cell["target"], cell["architecture"]
            suffix = "-aarch64" if architecture == "aarch64" else ""
            if (cell["mock_config"] != f"{name}-ci-{family}{suffix}"
                    or cell.get("r2_path") != f"{family}/{name}-{architecture}"):
                raise ValueError(f"native Alma build {cell['id']} has incompatible namespace or mock config")
        cell.update(
            {
                "engine": "build-chain",
                "format": "rpm",
                "runner": cell.get("runner") or runner_for(str(cell["architecture"])),
                "verify_image": str(cell.get("verify_image") or cell["image"]),
                "package": "",
                "recipe": "",
                "family": str(cell.get("family") or "native"),
                "r2_path": str(cell.get("r2_path") or ""),
                "tiers": str(cell.get("tiers") or ""),
                "canary_tiers": str(cell.get("canary_tiers") or ""),
                "capabilities": [],
                "track": str(cell.get("track") or "stable"),
                "series": str(cell.get("series") or ""),
                "dependency_tree": str(cell.get("dependency_tree") or ""),
                "target_queue": str(cell.get("target_queue") or ""),
                "canary": bool(cell.get("canary", False)),
                "uses_distgit": "distgit:" in (root / str(cell["manifest"])).read_text(encoding="utf-8"),
            }
        )
        cells.append(cell)
    return cells


def all_cells(root: pathlib.Path) -> list[dict[str, Any]]:
    cells = tideforge_cells(root) + native_cells(root)
    ids = [cell["id"] for cell in cells]
    if len(ids) != len(set(ids)):
        raise ValueError("package factory cell IDs must be unique")
    return sorted(cells, key=lambda cell: cell["id"])


def declared_consumer_providers(
    root: pathlib.Path,
    factory: dict | factory_contract.FactoryContract,
    cells: list[dict],
) -> dict:
    """Recipe declarations provide build work; native receipts prove satisfaction."""
    if isinstance(factory, factory_contract.FactoryContract):
        adapters = [adapter.as_dict() for adapter in factory.consumer_adapters.values()]
        catalog = factory.dependency_catalog
    else:
        adapters = list(factory.get("consumer_adapters", {}).values())
        catalog = factory.get("dependency_catalog") or {}
    providers = []
    for cell in cells:
        if cell["engine"] != "tideforge":
            continue
        path = root / cell["recipe"]
        recipe = load_yaml(path)
        manager = {"rpm": "dnf", "deb": "apt", "pkg.tar.zst": "pacman"}.get(cell["format"])
        matching = [adapter for adapter in adapters if adapter.get("target") == cell["target"]]
        managers = {adapter.get("manager", manager) for adapter in matching}
        if len(managers) > 1:
            raise ValueError("factory target maps to conflicting native consumer managers")
        manager = next(iter(managers), manager)
        baselines = {baseline for adapter in matching for platform, arch in adapter.get("architectures", {}).items()
                     if arch == cell["architecture"] for baseline in adapter.get("cpuBaselines", [])
                     if (baseline == "armv8-a") == (platform == "linux/arm64")}
        for baseline in sorted(baselines):
            provider = {"id": cell["id"] + ":" + baseline, "name": recipe["name"],
                        "nativeExpression": recipe["name"], "manager": manager,
                        "target": cell["target"], "architecture": cell["architecture"],
                        "cpuBaseline": baseline, "cellId": cell["id"],
                        "sourceIdentity": {"path": cell["recipe"], "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()},
                        "declaredVersion": str(recipe.get("version", "")), "readiness": False}
            for phase, output in (("build", "buildDependencies"), ("runtime", "runtimeDependencies")):
                dependencies = (recipe.get("dependencies") or {}).get(phase) or {}
                expressions = list(dependencies.get("common") or []) + list((dependencies.get("targets") or {}).get(cell["target"]) or [])
                for capability in dependencies.get("capabilities") or []:
                    mapping = catalog.get(capability, {}).get(cell["target"])
                    expressions.extend(list(mapping) if isinstance(mapping, (list, tuple)) else ["unmapped-capability:" + capability])
                provider[output] = [{"nativeExpression": expression} for expression in expressions]
            providers.append(provider)
    return {"providers": providers}


def consumer_factory_plan(args: argparse.Namespace, cells: list[dict]) -> dict | None:
    inputs = [args.consumer_contracts, args.consumer_root, args.consumer_revision, args.consumer_required_targets]
    if not any(inputs):
        if args.consumer_provider_catalog or args.consumer_plan_output:
            raise ValueError("consumer inputs are required for a provider catalog or plan output")
        return None
    if not all(inputs):
        raise ValueError("consumer contracts, root, immutable revision and required coverage must be supplied together")
    contracts = consumer_contract.load_contracts(*[args.consumer_contracts, args.consumer_root,
                                                  args.consumer_revision, args.consumer_required_targets])
    contract = factory_contract.load_contract(args.root / "manifests/package-factory.yaml")
    factory = contract.as_dict()
    queues = {}
    for path in sorted((args.root / "manifests/target-queues").glob("*.yaml")):
        for target, queue in (load_yaml(path).get("queues") or {}).items():
            queues.setdefault(target, {})[path.stem] = queue.get("roots", [])
    factory["_consumer_queues"] = queues
    catalog = (consumer_contract.read_json(args.consumer_provider_catalog) if args.consumer_provider_catalog
               else declared_consumer_providers(args.root, contract, cells))
    report = consumer_contract.plan_consumers(contracts, factory, cells, catalog)
    if args.consumer_plan_output:
        args.consumer_plan_output.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    return report


def bind_consumer_cells(cells: list[dict], selected: list[dict], report: dict) -> list[dict]:
    """Rebuild dependents, keeping unrelated cells and consumers out of the selection."""
    by_id = {cell["id"]: cell for cell in cells}
    selected_by_id = {cell["id"]: copy.deepcopy(cell) for cell in selected}
    # The registered id, not base_id: a canary extended with added tiers has a
    # base_id of its own, and continuations do not exist yet at this point.
    affected = {cell["id"].removesuffix("-canary") for cell in selected}
    changed = True
    while changed:
        changed = False
        for parent, dependencies in report["dependencyCells"].items():
            if set(dependencies) & affected and parent not in affected:
                affected.add(parent)
                if parent in by_id:
                    selected_by_id[parent] = copy.deepcopy(by_id[parent])
                changed = True
    consumers = {row["targetKey"]: row for row in report["consumers"]}
    for cell in selected_by_id.values():
        identity = cell["id"].removesuffix("-canary")
        bindings = []
        for key in report["cellBindings"].get(identity, []):
            row = consumers[key]
            bindings.append({field: row[field] for field in ("target", "sourceRevision", "contractDigest", "baseDigest", "baseReference", "approvedSources")})
        if bindings:
            cell["consumer_bindings"] = bindings
    return sorted(selected_by_id.values(), key=lambda cell: cell["id"])


def affected_formats(changed: set[str]) -> set[str] | None:
    if changed & COMMON_INPUTS or any(TIDEFORGE_COMMON_MODULE.match(path) for path in changed):
        return None
    formats = set()
    for path, selected in FORMAT_INPUTS.items():
        if path in changed:
            formats.update(selected)
    return formats


def select_cells(
    cells: list[dict[str, Any]],
    changed_files: list[str] | None,
    *,
    changed_targets: set[str] | None = None,
    changed_native_ids: set[str] | None = None,
    changed_capabilities: set[tuple[str, str]] | None = None,
    changed_graph_ids: set[str] | None = None,
    canary_common: bool = False,
    root: pathlib.Path | None = None,
    added_tiers: dict[str, list[str]] | None = None,
    added_targets: dict[str, set[str]] | None = None,
    package_cells: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """The cells a change set must build.

    ``added_tiers`` maps a build-order manifest to the bootstrap tiers that
    gained packages in it (see added_bootstrap_tiers). ``added_targets`` maps a
    package whose recipe only gained targets to those targets (see
    added_recipe_targets); any other changed recipe builds every target.
    ``package_cells`` maps a registered id to the cell that builds that chain's
    changed packages (see package_bounded_cells).
    """
    if changed_files is None:
        return cells
    changed = {path.strip() for path in changed_files if path.strip()}
    if not changed:
        return []
    # Cells whose build order only gained bootstrap packages, by registered id.
    extended: dict[str, dict[str, Any]] = {}
    if canary_common and root is not None:
        for cell in cells:
            candidate = extended_canary(root, cell, changed, added_tiers or {})
            if candidate is not None:
                extended[cell["id"]] = candidate
    package_cells = package_cells or {}
    extended.update(package_cells)

    def with_package_cells(chosen: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Add the chains whose own packages changed next to a shared manifest."""
        picked = {cell["id"] for cell in chosen}
        return chosen + [cell for name, cell in package_cells.items() if name not in picked]

    formats = affected_formats(changed)
    changed_packages = {match.group(1) for path in changed if (match := RECIPE_CHANGE.match(path))}

    def recipe_changed(cell: dict[str, Any]) -> bool:
        package = cell["package"]
        if cell["engine"] != "tideforge" or package not in changed_packages:
            return False
        return package not in (added_targets or {}) or cell["target"] in added_targets[package]

    def changed_chain(cell: dict[str, Any]) -> dict[str, Any] | None:
        """What a chain's own changes need next to a shared edit, or None.

        An edit to shared code, a target contract or another cell's row must not
        deselect them. A pull request bounds changes that the canary tiers cover
        to those tiers. Cells in ``extended`` already have their own bound.
        """
        if cell["engine"] != "build-chain" or root is None or cell["id"] in extended:
            return None
        if cell["manifest"] in changed:
            return cell
        owned = owned_native_sources(root, cell, changed)
        if not owned:
            return None
        canary_tiers = str(cell.get("canary_tiers") or "").split(",")
        if canary_common and all(build_tool or tier in canary_tiers for _, build_tool, tier in owned):
            return bound_to_canary_tiers([cell])[0]
        return cell

    def with_changed(cells_of_edit: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A shared manifest's own cells, plus what changed beside it."""
        picked = {cell["id"] for cell in cells_of_edit}
        chosen = []
        for cell in cells:
            if cell["id"] in picked or recipe_changed(cell):
                chosen.append(cell)
            elif (chain := changed_chain(cell)) is not None:
                chosen.append(chain)
            elif cell["id"] in extended and cell["id"] not in package_cells:
                chosen.append(extended[cell["id"]])
        return with_package_cells(chosen)

    if formats is None:
        if not canary_common:
            return cells
        # One canary per contract covers the shared code; a recipe changed in
        # the same diff still builds its own cells.
        # canary_cells() may have collapsed an extended cell into another
        # family's representative; that representative stays, and it is added.
        chains = [chain for cell in cells if (chain := changed_chain(cell)) is not None]
        replaced = {chain["id"].removesuffix("-canary") for chain in chains} | extended.keys()
        canaries = [
            cell
            for cell in canary_cells(cells)
            if cell["id"].removesuffix("-canary") not in replaced
        ] + list(extended.values()) + chains
        picked = {cell["id"] for cell in canaries}
        return canaries + [
            cell
            for cell in cells
            if recipe_changed(cell) and cell["id"] not in picked
        ]
    if "manifests/package-factory.yaml" in changed:
        if changed_targets is None:
            return cells
        # Registry rows edited in the same diff.
        rows: set[str] | None = set()
        if "manifests/package-builds.yaml" in changed:
            rows = changed_native_ids
        if rows is None:
            return cells
        return with_changed([
            cell
            for cell in cells
            if cell["id"] in rows
            or cell["target"] in changed_targets
            or (
                cell["engine"] == "tideforge"
                and changed_capabilities is not None
                and any((capability, cell["target"]) in changed_capabilities for capability in cell["capabilities"])
            )
        ])
    if "manifests/package-builds.yaml" in changed:
        if changed_native_ids is None:
            return cells
        return with_changed([cell for cell in cells if cell["id"] in changed_native_ids])
    graph_paths = {
        path for path in changed if DEPENDENCY_TREE_CHANGE.match(path) or TARGET_QUEUE_CHANGE.match(path)
    }
    if graph_paths:
        graph_cells = [
            cell
            for cell in cells
            if cell["dependency_tree"] in graph_paths or cell["target_queue"] in graph_paths
        ]
        if changed_graph_ids is not None:
            graph_cells = [cell for cell in graph_cells if cell["id"] in changed_graph_ids]
        # Queue policy is shared by release families. A queue-only PR must not
        # rebuild all of them in full (run 39466490732 selected twelve chains).
        # Preserve full builds for actual manifest/source edits in the same diff.
        owners = [
            cell for cell in cells
            if recipe_changed(cell)
            or (cell["engine"] == "build-chain" and any(
                path == cell["manifest"]
                or any(path.startswith(prefix) for prefix in cell["source_paths"])
                for path in changed
            ))
        ]
        owner_ids = {cell["id"] for cell in owners}
        shared = [cell for cell in graph_cells if cell["id"] not in owner_ids]
        if canary_common and not any(DEPENDENCY_TREE_CHANGE.match(path) for path in graph_paths):
            native = [cell for cell in shared if cell["engine"] == "build-chain"]
            shared = [cell for cell in shared if cell["engine"] != "build-chain"]
            shared += bound_to_canary_tiers(native)
        # A dependency-tree edit that selects the chain still builds all of it.
        full = (
            {cell["id"] for cell in graph_cells}
            if any(DEPENDENCY_TREE_CHANGE.match(path) for path in graph_paths)
            else set()
        )
        owners = [
            cell if cell["id"] in full else package_cells.get(cell["id"], cell) for cell in owners
        ]
        return owners + shared
    canary_formats: set[str] = set()
    if canary_common:
        # A renderer backend is shared code like the rest of tideforge_compiler:
        # canaries of its format cover it. Format scripts keep every cell.
        backends = {path for path in changed if path.startswith(TIDEFORGE_BACKENDS)}
        canary_formats = affected_formats(backends) or set()
        formats = affected_formats(changed - backends) or set()
    selected = []
    # Cells pulled ONLY because shared renderer code moved, or because a
    # build-tool-only source moved. The former cannot alter package inputs;
    # the latter is exercised in its own first tier. Both are bounded on PRs
    # rather than rebuilding every family end to end.
    renderer_only = []
    for cell in cells:
        if recipe_changed(cell):
            selected.append(cell)
            continue
        if formats and cell["format"] in formats:
            selected.append(cell)
            continue
        # Checked BEFORE the renderer rules: an ordinary package source or
        # manifest change builds for real. Build-tool-only source changes are
        # safe to bound to the first tier on the PR gate.
        if cell["engine"] == "build-chain":
            if root is None:
                owned = []
                owns_change = any(
                    path == cell["manifest"]
                    or any(path.startswith(prefix) for prefix in cell["source_paths"])
                    for path in changed
                )
            else:
                owned = owned_native_sources(root, cell, changed)
                owns_change = cell["manifest"] in changed or bool(owned)
            if cell["id"] in extended:
                selected.append(extended[cell["id"]])
                continue
            if owns_change:
                # The PR gate may bound this cell to its canary tier(s) only when
                # that still builds every changed package: each changed source is
                # a build tool (exercised in its own first tier) or itself lives
                # in a canary tier (the canary builds that whole tier). A change
                # to the cell's own manifest (other than the added bootstrap
                # packages handled above), or to a package in any later tier,
                # still builds the real chain.
                canary_tiers = {t for t in str(cell.get("canary_tiers") or "").split(",") if t}
                if (
                    canary_common
                    and owned
                    and cell["manifest"] not in changed
                    and all(build_tool or tier in canary_tiers for _, build_tool, tier in owned)
                ):
                    renderer_only.append(cell)
                else:
                    selected.append(cell)
                continue
        if touches_native_inputs(changed) and cell["engine"] == "build-chain":
            renderer_only.append(cell)
            continue
        if (changed & build_chain_inputs.DISTGIT_INPUTS
                and cell["engine"] == "build-chain" and cell["uses_distgit"]):
            renderer_only.append(cell)
    if canary_common:
        renderer_only = bound_to_canary_tiers(renderer_only)
        picked = {cell["id"].removesuffix("-canary") for cell in selected + renderer_only}
        renderer_only += [
            cell
            for cell in canary_cells([cell for cell in cells if cell["format"] in canary_formats])
            if cell["id"].removesuffix("-canary") not in picked
        ]
    return selected + renderer_only


def extended_canary(
    root: pathlib.Path,
    cell: dict[str, Any],
    changed: set[str],
    added_tiers: dict[str, list[str]],
) -> dict[str, Any] | None:
    """The cell bounded to its canary tiers plus the tiers that gained packages.

    None when that would not build every changed package: the manifest changed
    in any other way, or a changed source lives in a tier outside the bound.
    """
    if cell["engine"] != "build-chain" or cell["manifest"] not in changed:
        return None
    added = added_tiers.get(cell["manifest"]) or []
    canary = [tier for tier in str(cell.get("canary_tiers") or "").split(",") if tier]
    if not added or not canary:
        return None
    wanted = {*canary, *added}
    owned = owned_native_sources(root, cell, changed)
    if not all(build_tool or tier in wanted for _, build_tool, tier in owned):
        return None
    tiers = [tier for tier in load_yaml(root / cell["manifest"])["tiers"] if tier["name"] in wanted]
    candidate = dict(cell)
    candidate["id"] += "-canary"
    candidate["tiers"] = ",".join(tier["name"] for tier in tiers)
    # The action key hashes base_id or id, but neither `tiers` nor the package
    # list of the build order. Without a digest of what this cell builds, it
    # could restore a result from before a package was added, to a canary tier
    # as much as to any other, and pass without building it.
    content = json.dumps(tiers, sort_keys=True, separators=(",", ":"), default=str).encode()
    digest = hashlib.sha256(content).hexdigest()[:12]
    candidate["base_id"] = "-".join([candidate["id"], *added, digest])
    return candidate


def changed_entries(root: pathlib.Path, base: str, manifest: str) -> set[str] | None:
    """Paths of the build-order entries added, edited or moved to a tier since base.

    None when anything but package entries changed, or when base is unreadable.
    """
    try:
        orders = [yaml_at_revision(root, base, manifest), load_yaml(root / manifest)]
        old, new = (
            [tier.get("packages") or [] for tier in order["tiers"]] for order in orders
        )
    except (OSError, subprocess.CalledProcessError, LookupError, ValueError, yaml.YAMLError):
        return None
    for order in orders:
        order["tiers"] = [{**tier, "packages": None} for tier in order["tiers"]]
    if orders[0] != orders[1]:
        return None
    return {
        str(package["path"]).rstrip("/")
        for before, after in zip(old, new, strict=True)
        for package in after
        if package not in before and package.get("path")
    }


# A literal version floor. A macro (mutter's) follows the published stack.
VERSION_FLOOR = re.compile(r"^BuildRequires:\s*(\S+)-devel\s*>=\s*\d", re.M)


def needed_providers(
    root: pathlib.Path, tiers: list[dict], by_name: dict[str, dict], wanted: set[str]
) -> set[str]:
    """``wanted`` plus what those entries need that no repository has yet.

    That is what an entry names in ``build_with``, and our own specs that its
    spec sets a version floor on: the repositories publish no build of ours until
    the chain has made one, so a bounded cell without the provider cannot resolve
    ``foo-devel >= N``. Every entry added is followed both ways in turn. A
    dist-git entry has no spec here, so its floors are left to the repositories.
    """
    entries = {
        package["path"].rstrip("/"): package for tier in tiers for package in tier["packages"]
    }
    ours = {
        path.rsplit("/", 1)[-1]: path
        for path, package in entries.items()
        if not package.get("distgit")
    }
    found, pending = set(wanted), list(wanted)
    while pending:
        path = pending.pop()
        needed = []
        for name in entries[path].get("build_with") or []:
            if name not in by_name:
                raise ValueError(f"build_with names no entry: {name}")
            needed.append(by_name[name]["path"].rstrip("/"))
        for spec in (root / path).glob("*.spec"):
            floors = VERSION_FLOOR.findall(spec.read_text(encoding="utf-8"))
            needed += [ours[name] for name in floors if name in ours]
        for provider in needed:
            if provider not in found:
                found.add(provider)
                pending.append(provider)
    return found


def package_bounded_cells(
    root: pathlib.Path,
    base: str | None,
    cells: list[dict[str, Any]],
    changed: set[str],
    added_tiers: dict[str, list[str]],
) -> dict[str, dict[str, Any]]:
    """What a pull request builds of each changed chain in PACKAGE_BOUNDED_FAMILIES.

    By registered id: the canary tiers plus the packages whose sources or
    build-order entries changed, and what needed_providers adds. When the build
    order changed in another way, the added bootstrap tiers (extended_canary) or
    the full chain. Raises when a changed package is in a directory of this
    chain alone, but not in its build order: no chain would build it.
    """
    result = {}
    for cell in cells:
        canary = {tier for tier in str(cell.get("canary_tiers") or "").split(",") if tier}
        if cell["family"] not in PACKAGE_BOUNDED_FAMILIES or not canary:
            continue
        manifest = cell["manifest"]
        tiers = [
            {
                "name": tier["name"],
                "packages": [
                    package
                    for package in tier.get("packages") or []
                    if package.get("path")
                    and cell["target"] not in (package.get("exclude_targets") or [])
                ],
            }
            for tier in load_yaml(root / manifest)["tiers"]
        ]
        listed = {package["path"].rstrip("/") for tier in tiers for package in tier["packages"]}
        shared = {
            prefix
            for other in cells
            if other["manifest"] != manifest
            for prefix in other["source_paths"]
        }
        sources, lost = set(), set()
        for path in changed:
            owner = next((entry for entry in listed if f"{path}/".startswith(f"{entry}/")), None)
            if owner:
                sources.add(owner)
                continue
            for prefix in set(cell["source_paths"]) - shared:
                name, slash, _ = path.removeprefix(prefix).partition("/")
                # A directory that is gone was removed together with its entry.
                if path.startswith(prefix) and slash and (root / prefix / name).is_dir():
                    lost.add(f"{prefix}{name}")
        if lost:
            names = ", ".join(sorted(lost))
            raise ValueError(f"{cell['id']}: changed but not in {manifest}: {names}")
        if not sources and manifest not in changed:
            continue
        entries: set[str] | None = set()
        if manifest in changed:
            entries = changed_entries(root, base, manifest) if base else None
        if entries is None:
            result[cell["id"]] = extended_canary(root, cell, changed, added_tiers) or cell
            continue
        # The same name that resolve-named-packages.py gives an entry.
        def name_of(package: dict[str, Any]) -> str:
            return str(package.get("distgit") or package["path"].rsplit("/", 1)[-1])

        wanted = sources | (entries & listed)
        by_name = {name_of(package): package for tier in tiers for package in tier["packages"]}
        try:
            needed = needed_providers(root, tiers, by_name, wanted)
        except ValueError as error:
            raise ValueError(f"{cell['id']}: {manifest}: {error}") from error
        plan = []
        for tier in tiers:
            packages = [
                package
                for package in tier["packages"]
                if tier["name"] in canary or package["path"].rstrip("/") in needed
            ]
            if packages:
                plan.append({"name": tier["name"], "packages": packages})

        candidate = dict(cell)
        candidate["id"] += "-canary"
        candidate["packages"] = ",".join(
            dict.fromkeys(name_of(package) for tier in plan for package in tier["packages"])
        )
        candidate["changed_packages"] = sorted(
            {name_of(package) for tier in plan for package in tier["packages"]
             if package["path"].rstrip("/") in wanted}
        )
        # No continuation resumes this cell, so one that runs out of time must
        # fail: the packages it deferred were never built.
        candidate["single_attempt"] = True
        # As in extended_canary: the action key covers base_id, not the list.
        content = json.dumps(plan, sort_keys=True, separators=(",", ":"), default=str).encode()
        digest = hashlib.sha256(content).hexdigest()[:12]
        candidate["base_id"] = f"{candidate['id']}-packages-{digest}"
        result[cell["id"]] = candidate
    return result


def bound_to_canary_tiers(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Same cells, each bounded to the FIRST tier of its own chain.

    Renderer-script changes have no package to attribute the edit to, so every
    build-chain family gets selected and each one rebuilds its entire chain.
    Build-tool-only source changes are bounded for the PR gate because the
    changed package is built in this first tier; nightly and publish legs still
    build the full chain. Measured on #576's gate, a two-line build-chain.sh
    fix pulled in 36 cells: xfce-el10-x86_64 took 51m, xfce-el10-aarch64 38m,
    and gnome50/51 ran past 50m without finishing -- for a change that could
    not alter what any of those packages compile to.

    This is deliberately NOT canary_cells(). That collapses to one cell per
    (engine, target, format, architecture), and every el10 rpm family shares
    that coordinate -- gnome50, gnome51, xfce and fprintd would become a single
    representative, so a renderer bug that only bites the gnome51 chain would
    sail through. Keeping every family and cutting the DEPTH preserves the
    coverage that matters here while removing the hours.

    Setting `tiers` also drops the -c1/-c2 continuations, which exist to resume
    a long chain and have nothing to resume from a single tier.

    The nightly, the publish legs and the fan-out never pass canary_common, so
    they are unaffected and still build every family end to end.
    """
    bounded = []
    for cell in cells:
        candidate = dict(cell)
        tiers = candidate.get("canary_tiers")
        if tiers:
            candidate["id"] += "-canary"
            candidate["tiers"] = tiers
        bounded.append(candidate)
    return bounded


def canary_cells(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One deterministic row per engine/target/format/architecture contract."""
    selected: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for cell in cells:
        coordinate = (
            str(cell["engine"]),
            str(cell["target"]),
            str(cell["format"]),
            str(cell["architecture"]),
        )
        candidate = dict(cell)
        if candidate["engine"] == "build-chain" and candidate.get("canary_tiers"):
            candidate["id"] += "-canary"
            candidate["tiers"] = candidate["canary_tiers"]
        current = selected.get(coordinate)
        if current is None or (candidate.get("canary") and not current.get("canary")):
            selected[coordinate] = candidate
    return sorted(selected.values(), key=lambda cell: cell["id"])


def owns_change(
    cell: dict[str, Any],
    changed: set[str],
    *,
    changed_native_ids: set[str] | None,
    changed_graph_ids: set[str] | None,
) -> bool:
    """True when the cell's OWN inputs moved, not merely shared code.

    A recipe directory, a build-chain manifest or source path, a changed
    package-builds row, or a dependency-tree/target-queue edit that resolves
    to this cell. Anything else selected the cell only because shared code
    (factory scripts, renderers, format adapters, a target contract) changed,
    and every cell in that set covers the same diff.
    """
    base_id = cell["id"].removesuffix("-canary")
    if cell["engine"] == "tideforge":
        prefix = cell["source_paths"][0]
        if any(path.startswith(prefix) for path in changed):
            return True
    elif any(
        path == cell["manifest"] or any(path.startswith(prefix) for prefix in cell["source_paths"])
        for path in changed
    ):
        return True
    return base_id in (changed_native_ids or set()) or base_id in (changed_graph_ids or set())


def round_robin(
    selected: list[dict[str, Any]],
    changed_files: list[str] | None,
    *,
    size: int,
    seed: int,
    changed_native_ids: set[str] | None = None,
    changed_graph_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep every own-change cell and a rotating slice of the shared-input cells.

    A pull request that touches shared code (scripts/tideforge.py, the cell
    workflow, build-chain.sh, a format adapter) selects one canary per family
    or target, 12-17 cells per push, and each covers the same diff. Building
    `size` of them per push, rotated by `seed` (the run number), keeps every
    PR gated while the push to main, the weekly build-chain schedule and any
    dispatch still plan the whole set. Returns (kept, deferred).
    """
    if size <= 0 or changed_files is None:
        return selected, []
    changed = {path.strip() for path in changed_files if path.strip()}
    shared = [
        cell
        for cell in selected
        if not owns_change(
            cell, changed, changed_native_ids=changed_native_ids, changed_graph_ids=changed_graph_ids
        )
    ]
    if len(shared) <= size:
        return selected, []
    # Architecture first so one window spans several families or targets
    # instead of one family's two architectures.
    shared.sort(key=lambda cell: (str(cell["architecture"]), cell["id"]))
    offset = (seed * size) % len(shared)
    picked = {shared[(offset + index) % len(shared)]["id"] for index in range(size)}
    deferred_ids = {cell["id"] for cell in shared} - picked
    kept = [cell for cell in selected if cell["id"] not in deferred_ids]
    deferred = [cell for cell in selected if cell["id"] in deferred_ids]
    return kept, deferred


def yaml_at_revision(root: pathlib.Path, revision: str, path: str) -> dict[str, Any]:
    completed = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    value = yaml.safe_load(completed.stdout)
    return value if isinstance(value, dict) else {}


def added_bootstrap_tiers(root: pathlib.Path, base: str, manifest: str) -> list[str]:
    """Bootstrap tiers that gained packages since base, in manifest order.

    Empty unless added packages and added tiers are the ONLY difference and
    every tier that gained a package is named ``bootstrap-*``. A removal, move,
    reorder, edited entry, layer tier or unreadable base therefore keeps the
    full chain.
    """
    try:
        old = yaml_at_revision(root, base, manifest)
        new = load_yaml(root / manifest)
    except (OSError, subprocess.CalledProcessError, ValueError, yaml.YAMLError):
        return []

    def without(mapping: dict[str, Any], key: str) -> dict[str, Any]:
        return {name: value for name, value in mapping.items() if name != key}

    def tiers_by_name(data: dict[str, Any]) -> dict[str, dict[str, Any]] | None:
        tiers = data.get("tiers")
        if not isinstance(tiers, list) or not all(
            isinstance(tier, dict)
            and isinstance(tier.get("name"), str)
            and isinstance(tier.get("packages") or [], list)
            for tier in tiers
        ):
            return None
        named = {tier["name"]: tier for tier in tiers}
        return named if len(named) == len(tiers) else None

    old_tiers, new_tiers = tiers_by_name(old), tiers_by_name(new)
    if not old_tiers or not new_tiers or without(old, "tiers") != without(new, "tiers"):
        return []
    if [name for name in new_tiers if name in old_tiers] != list(old_tiers):
        return []
    gained = []
    for name, tier in new_tiers.items():
        packages = tier.get("packages") or []
        previous = old_tiers.get(name)
        kept: list[Any] = []
        if previous is not None:
            if without(previous, "packages") != without(tier, "packages"):
                return []
            kept = previous.get("packages") or []
            # Every old entry must still be there, unchanged and in order.
            remaining = iter(packages)
            if not all(any(entry == package for package in remaining) for entry in kept):
                return []
        if len(packages) > len(kept):
            gained.append(name)
    return gained if all(name.startswith("bootstrap-") for name in gained) else []


def added_recipe_targets(
    root: pathlib.Path, base: str, changed: list[str]
) -> dict[str, set[str]]:
    """Targets added since base, for each package whose recipe only gained targets.

    A package is absent, and so builds every target, unless its package.yaml is
    the only file that changed in its directory and differs from base only by
    added ``targets`` entries and those targets' ``dependencies.<phase>.targets``
    and ``ci.peers`` keys. A new recipe or an unreadable base is absent too.
    """
    files: dict[str, set[str]] = {}
    for path in changed:
        if match := RECIPE_CHANGE.match(path.strip()):
            files.setdefault(match.group(1), set()).add(path.strip())

    def without(recipe: dict[str, Any], added: set[str]) -> dict[str, Any]:
        """The recipe minus its target list and the added targets' own keys."""
        rest = {key: value for key, value in recipe.items() if key != "targets"}
        ci = rest.pop("ci", None) or {}
        if isinstance(ci, dict) and isinstance(ci.get("peers"), dict):
            peers = {key: value for key, value in ci["peers"].items() if key not in added}
            ci = {key: value for key, value in ci.items() if key != "peers"}
            if peers:
                ci["peers"] = peers
        if ci:
            rest["ci"] = ci
        dependencies = rest.pop("dependencies", None)
        if not isinstance(dependencies, dict):
            return {**rest, "dependencies": dependencies or {}}
        phases = {}
        for phase, block in dependencies.items():
            if isinstance(block, dict) and isinstance(block.get("targets"), dict):
                kept = {key: value for key, value in block["targets"].items() if key not in added}
                block = {key: value for key, value in block.items() if key != "targets"}
                if kept:
                    block["targets"] = kept
            if block:
                phases[phase] = block
        return {**rest, "dependencies": phases}

    result = {}
    for package, paths in files.items():
        recipe = f"packages/{package}/package.yaml"
        if paths != {recipe}:
            continue
        try:
            old, new = yaml_at_revision(root, base, recipe), load_yaml(root / recipe)
        except (OSError, subprocess.CalledProcessError, ValueError, yaml.YAMLError):
            continue
        before, after = old.get("targets"), new.get("targets")
        if not isinstance(before, list) or not isinstance(after, list):
            continue
        added = {target for target in after if target not in before}
        if not added or [target for target in after if target not in added] != before:
            continue
        # repr, because == calls 1, 1.0 and true the same value.
        if repr(without(old, added)) == repr(without(new, added)):
            result[package] = added
    return result


# Which contract keys can change a cell's outcome is decided in ONE place,
# scripts/factory_contract.py, because scripts/tideforge-action-cache.py has
# to answer the same question for its action key (#473). This used to be a
# local table here covering only published_index for deb and pkg.tar.zst —
# added after declaring the served apt indexes re-planned every deb cell,
# a family whose pre-existing breakage then blocked a measurement-only
# change (run 32397627179). The action key had no equivalent, so a bucket
# WRITE path rebuilt every cell on its target.
_pipeline_view = factory_contract.build_view


def contract_at_revision(
    root: pathlib.Path, revision: str, path: str
) -> factory_contract.FactoryContract | None:
    completed = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    if not completed.stdout.strip():
        return None
    return factory_contract.load_contract_text(
        completed.stdout, source=f"{revision}:{path}"
    )


def changed_contracts(
    root: pathlib.Path, base: str
) -> tuple[set[str], set[str], set[tuple[str, str]]]:
    """Return semantic target/native changes relative to base.

    Missing or unreadable base data fails toward rebuilding every affected
    class by raising; the caller then leaves its selector as ``None``.
    """
    current_factory = factory_contract.load_contract(root / "manifests/package-factory.yaml")
    old_factory = contract_at_revision(root, base, "manifests/package-factory.yaml")
    current_targets = current_factory.targets
    old_targets = old_factory.targets if old_factory is not None else {}
    target_ids = set(current_targets) | set(old_targets)
    changed_targets = {
        target
        for target in target_ids
        if _pipeline_view(current_targets.get(target)) != _pipeline_view(old_targets.get(target))
    }

    current_catalog = current_factory.dependency_catalog
    old_catalog = old_factory.dependency_catalog if old_factory is not None else {}
    changed_capabilities: set[tuple[str, str]] = set()
    for capability in set(current_catalog) | set(old_catalog):
        current_mapping = current_catalog.get(capability) or {}
        old_mapping = old_catalog.get(capability) or {}
        for target in set(current_mapping) | set(old_mapping):
            if current_mapping.get(target) != old_mapping.get(target):
                changed_capabilities.add((str(capability), str(target)))

    current_registry = load_yaml(root / "manifests/package-builds.yaml")
    old_registry = yaml_at_revision(root, base, "manifests/package-builds.yaml")
    current_rows = {str(row.get("id")): row for row in current_registry.get("native_builds") or []}
    old_rows = {str(row.get("id")): row for row in old_registry.get("native_builds") or []}
    row_ids = set(current_rows) | set(old_rows)
    changed_rows = {row for row in row_ids if current_rows.get(row) != old_rows.get(row)}
    return changed_targets, changed_rows, changed_capabilities


def changed_graph_cells(
    root: pathlib.Path, base: str, cells: list[dict[str, Any]], changed: list[str]
) -> set[str]:
    """Select semantic release-track and target-queue slices."""
    selected: set[str] = set()
    for path in changed:
        if DEPENDENCY_TREE_CHANGE.match(path):
            current = load_yaml(root / path)
            old = yaml_at_revision(root, base, path)
            current_common = {key: value for key, value in current.items() if key != "tracks"}
            old_common = {key: value for key, value in old.items() if key != "tracks"}
            referencing = [cell for cell in cells if cell["dependency_tree"] == path]
            if current_common != old_common:
                selected.update(cell["id"] for cell in referencing)
                continue
            current_tracks = current.get("tracks") or {}
            old_tracks = old.get("tracks") or {}
            changed_tracks = {
                track
                for track in set(current_tracks) | set(old_tracks)
                if current_tracks.get(track) != old_tracks.get(track)
            }
            selected.update(cell["id"] for cell in referencing if cell["track"] in changed_tracks)
        elif TARGET_QUEUE_CHANGE.match(path):
            current = load_yaml(root / path).get("queues") or {}
            old = yaml_at_revision(root, base, path).get("queues") or {}
            changed_targets = {
                target
                for target in set(current) | set(old)
                if current.get(target) != old.get(target)
            }
            selected.update(
                cell["id"]
                for cell in cells
                if cell["target_queue"] == path and cell["target"] in changed_targets
            )
    return selected


def select_by(cells: list[dict[str, Any]], selector: str) -> list[dict[str, Any]]:
    """Filter by a stable cell ID or a data field (``target=``/``family=``)."""
    if not selector:
        return cells
    if "=" not in selector:
        selected = [cell for cell in cells if cell["id"] == selector]
    else:
        field, value = selector.split("=", 1)
        if field not in {"target", "family", "engine", "architecture", "track", "series"} or not value:
            raise ValueError(f"unsupported package factory selector: {selector}")
        selected = [cell for cell in cells if str(cell[field]) == value]
    if not selected:
        raise ValueError(f"package factory selector matched no cells: {selector}")
    return selected


def is_full_chain_cell(cell: dict) -> bool:
    return cell.get("engine") == "build-chain" and not any(
        cell.get(bound) for bound in ("tiers", "packages", "canary")
    )


def is_hummingbird_full_chain(cell: dict) -> bool:
    return cell.get("family") == "hummingbird-desktops" and is_full_chain_cell(cell)


def continuation_count(cell: dict) -> int:
    if not is_full_chain_cell(cell):
        return 0
    count = cell.get("continuation_shards", 2)
    if isinstance(count, bool) or not isinstance(count, int) or not 0 <= count <= 5:
        raise ValueError(f"{cell['id']}: continuation_shards must be an integer from 0 to 5")
    return count


def selection_batches(selected: list[dict], source_revision: str) -> dict:
    """Reserve continuation capacity without discarding any selected cell."""
    if not re.fullmatch(r"[0-9a-f]{40}", source_revision):
        raise ValueError("batch source revision must be a full immutable SHA")
    identities = [cell["id"] for cell in selected]
    if len(identities) != len(set(identities)):
        raise ValueError("batch selection has duplicate cell IDs")
    canonical = json.dumps({"sourceRevision": source_revision, "cells": selected},
                           sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    identity = "sha256:" + hashlib.sha256(canonical).hexdigest()
    original = [selected[index:index + 200] for index in range(0, len(selected), 200)] or [[]]
    shard_count = max(3, max((continuation_count(cell) + 1 for cell in selected), default=0))
    while len(original) < shard_count:
        original.append([])
    reserved = [
        sum(continuation_count(cell) >= index for cell in original[0])
        for index in range(1, shard_count)
    ]
    if (len(original) <= 3
            and not any(is_full_chain_cell(cell) for shard in original[1:] for cell in shard)
            and all(len(original[index + 1]) + reserved[index] <= 200
                    for index in range(shard_count - 1))):
        batches = [original]
    else:
        native = [cell for cell in selected if is_full_chain_cell(cell)]
        recipes = [cell for cell in selected if not is_full_chain_cell(cell)]
        batches = []
        while native or recipes:
            shards = [[] for _ in range(shard_count)]
            reserved = [0] * shard_count
            while native:
                cell = native[0]
                depth = continuation_count(cell)
                if len(shards[0]) >= 200 or any(reserved[index] >= 200
                                                for index in range(1, depth + 1)):
                    break
                native.pop(0)
                shards[0].append(cell)
                for index in range(1, depth + 1):
                    reserved[index] += 1
            # Keep ordinary overflow on the original three lanes. The extra
            # lanes exist only for cells that explicitly need deeper resumes.
            for index in range(min(shard_count, 3)):
                capacity = 200 - len(shards[index]) - reserved[index]
                if capacity > 0:
                    shards[index].extend(recipes[:capacity])
                    recipes = recipes[capacity:]
            if not any(shards):
                raise ValueError("could not fit selected cells and continuations into factory shards")
            batches.append(shards)
    return {"selection_digest": identity, "shards": batches,
            "planned_batches": [{"batch_index": index, "cells": [cell["id"] for shard in batch for cell in shard]}
                                for index, batch in enumerate(batches)]}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    parser.add_argument("--changed-files", type=pathlib.Path)
    parser.add_argument("--base", help="base git revision for semantic manifest diffs")
    parser.add_argument("--cell", help="optional exact cell ID for a manual run")
    parser.add_argument("--selector", help="cell ID or target=/family=/engine=/architecture=")
    parser.add_argument("--canary-common", action="store_true")
    parser.add_argument(
        "--changed-packages-only",
        action="store_true",
        help="pull requests: build a Hummingbird chain's canary tiers and changed packages only",
    )
    parser.add_argument("--single-attempt", action="store_true")
    parser.add_argument(
        "--desktop-fanout",
        action="store_true",
        help=(
            "route full-chain Hummingbird cells to the per-desktop fan-out job "
            "instead of build shards (#821)"
        ),
    )
    parser.add_argument("--expected-source-revision")
    parser.add_argument("--batch-index", type=int, default=0)
    parser.add_argument("--selection-digest")
    parser.add_argument(
        "--round-robin-size",
        type=int,
        default=0,
        help="pull requests: build only this many shared-input cells, rotated by --round-robin-seed",
    )
    parser.add_argument(
        "--no-unresumable-continuations",
        action="store_true",
        help="pull requests: do not emit continuations for alma10-* cells, which have no resume path off main",
    )
    parser.add_argument("--round-robin-seed", type=int, default=0, help="rotation seed (the run number)")
    parser.add_argument("--github-output", type=pathlib.Path)
    parser.add_argument("--consumer-contracts", type=pathlib.Path)
    parser.add_argument("--consumer-root", type=pathlib.Path)
    parser.add_argument("--consumer-revision")
    parser.add_argument("--consumer-required-targets", type=pathlib.Path)
    parser.add_argument("--consumer-provider-catalog", type=pathlib.Path)
    parser.add_argument("--consumer-plan-output", type=pathlib.Path)
    args = parser.parse_args()
    try:
        cells = all_cells(args.root)
        changed = None
        if args.changed_files:
            changed = args.changed_files.read_text(encoding="utf-8").splitlines()
        target_changes = native_changes = capability_changes = graph_changes = None
        if args.base:
            try:
                target_changes, native_changes, capability_changes = changed_contracts(args.root, args.base)
                graph_changes = changed_graph_cells(args.root, args.base, cells, changed or [])
            except (OSError, subprocess.CalledProcessError, ValueError, yaml.YAMLError):
                # Fail toward building all cells in a changed manifest class.
                target_changes = native_changes = capability_changes = graph_changes = None
        added_tiers = {}
        if args.base and args.canary_common:
            manifests = {cell["manifest"] for cell in cells if cell["engine"] == "build-chain"}
            added_tiers = {
                manifest: added_bootstrap_tiers(args.root, args.base, manifest)
                for manifest in sorted(manifests & {path.strip() for path in changed or []})
            }
        added_targets = {}
        if args.base:
            added_targets = added_recipe_targets(args.root, args.base, changed or [])
        package_cells = {}
        if args.changed_packages_only:
            package_cells = package_bounded_cells(
                args.root, args.base, cells, {path.strip() for path in changed or []}, added_tiers
            )
            for name, cell in package_cells.items():
                if "changed_packages" in cell:
                    names = " ".join(cell["changed_packages"]) or "none"
                    print(f"{name}: changed packages: {names}", file=sys.stderr)
        selected = select_cells(
            cells,
            changed,
            package_cells=package_cells,
            added_tiers=added_tiers,
            added_targets=added_targets,
            changed_targets=target_changes,
            changed_native_ids=native_changes,
            changed_capabilities=capability_changes,
            changed_graph_ids=graph_changes,
            root=args.root,
            canary_common=args.canary_common,
        )
        deferred: list[dict[str, Any]] = []
        if not args.cell and not args.selector:
            selected, deferred = round_robin(
                selected,
                changed,
                size=args.round_robin_size,
                seed=args.round_robin_seed,
                changed_native_ids=native_changes,
                changed_graph_ids=graph_changes,
            )
        if deferred:
            print(
                f"round-robin: building {len(selected)} cells, deferring {len(deferred)} shared-input "
                f"cells to the push to main: {' '.join(cell['id'] for cell in deferred)}",
                file=sys.stderr,
            )
        if args.cell:
            selected = select_by(cells, args.cell)
        if args.selector:
            selected = select_by(selected, args.selector)
        consumer_plan = consumer_factory_plan(args, cells)
        if consumer_plan is not None:
            selected = bind_consumer_cells(cells, selected, consumer_plan)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"package-factory planner failed closed: {exc}", file=sys.stderr)
        return 2
    try:
        source_revision = subprocess.run(["git", "-C", str(args.root), "rev-parse", "HEAD"],
                                         check=True, capture_output=True, text=True).stdout.strip()
        if args.single_attempt:
            if (not args.cell or args.selector or args.changed_files or args.base
                    or args.canary_common or args.batch_index != 0 or args.selection_digest
                    or args.expected_source_revision != source_revision
                    or len(selected) != 1 or selected[0]["id"] != args.cell
                    or selected[0].get("engine") != "build-chain"
                    or selected[0].get("tiers") or selected[0].get("canary")):
                raise ValueError(
                    "single attempt needs one exact full-chain cell and matching source revision"
                )
            selected = [dict(selected[0], single_attempt=True)]
        batch_plan = selection_batches(selected, source_revision)
        if args.batch_index < 0 or args.batch_index >= len(batch_plan["shards"]):
            raise ValueError("batch index outside complete selection")
        if args.selection_digest is not None and args.selection_digest != batch_plan["selection_digest"]:
            raise ValueError("selection digest does not match pinned source and inventory")
    except (ValueError, subprocess.SubprocessError) as exc:
        print(f"package-factory batching failed closed: {exc}", file=sys.stderr)
        return 2
    selection = selected
    shards = batch_plan["shards"][args.batch_index]
    selected = [cell for shard in shards for cell in shard]

    # Continuation shards for full-chain build-chain cells.
    #
    # A large desktop family does not fit one job: the soft deadline
    # (CHAIN_BUDGET_SECONDS) ends the cell cleanly at
    # ~4.5h with the rest DEFERRED, and before this the next attempt was
    # tomorrow's schedule -- ~5.5h of chain per day, weeks to converge.
    # Continuation shards extend available build time using mechanisms that
    # already exist:
    #
    #   * the continuation carries base_id = the original cell id; the
    #     partial artifact is NAMED by base_id, so the resume step restores
    #     the previous shard's output (same-run artifacts are visible to the
    #     API once finalized -- pinned by an existing test);
    #   * the action key is derived from inputs, which are identical, so if
    #     an earlier shard FINISHED the chain and recorded its ActionResult,
    #     the continuation cache-hits and skips the build entirely;
    #   * a continuation that runs out of budget defers again, uploads a
    #     bigger partial under the same base_id name (overwrite), and the
    #     cache stays unwritten -- exactly the single-shard semantics.
    #
    # Only full-chain cells continue: a TIERS-scoped dispatch asked for a
    # bounded slice, and tideforge cells build one package with no partial
    # progress to resume. Canary cells (canary=true) are bounded by
    # construction and excluded for the same reason.
    def _continuation(cell: dict, suffix: str) -> dict:
        cont = dict(cell)
        cont["base_id"] = cell.get("base_id") or cell["id"]
        cont["id"] = f"{cell['id']}-{suffix}"
        return cont

    # The per-desktop fan-out (#1409) builds these as one cell split across
    # parallel owner jobs, so they take no build shard and no continuation.
    fanout = [
        cell for cell in shards[0]
        if args.desktop_fanout and not args.single_attempt and is_hummingbird_full_chain(cell)
    ]
    shards[0] = [cell for cell in shards[0] if cell not in fanout]
    # selection_batches reserves room in every continuation shard.
    full_chain = [
        cell for cell in shards[0]
        if is_full_chain_cell(cell)
        and not args.single_attempt
    ]
    for shard_index in range(1, len(shards)):
        for cell in full_chain:
            if shard_index > continuation_count(cell):
                continue
            if len(shards[shard_index]) >= 200:
                print("package-factory planner: continuation shard is full; "
                      "dropping would silently halve chain throughput",
                      file=sys.stderr)
                return 2
            # A pull_request has no authenticated Alma candidate resume (the
            # workflow's "Prepare authenticated Alma candidate resume" step runs
            # only for dispatch/push/schedule, and the generic partial resume
            # skips alma10-*), so an alma10 continuation restarts the chain from
            # tier 0 and repeats the previous shard's work. Measured
            # 2026-10-31..11-06: 8.3k job-min across 88 such PR continuations,
            # every one red.
            if args.no_unresumable_continuations and str(cell.get("mock_config", "")).startswith("alma10-"):
                continue
            shards[shard_index].append(_continuation(cell, f"c{shard_index}"))

    matrices = [json.dumps({"include": shard}, separators=(",", ":")) for shard in shards]
    pending = [batch for batch in batch_plan["planned_batches"] if batch["batch_index"] > args.batch_index]
    result = {"count": len(selected), "matrices": matrices,
              "batch_index": args.batch_index, "batch_count": len(batch_plan["shards"]),
              "source_revision": source_revision, "selection_count": len(selection),
              "selection_digest": batch_plan["selection_digest"], "selection_inventory": selection,
              "planned_batches": batch_plan["planned_batches"], "pending_batches": pending,
              "pending_cells": [cell for batch in pending for cell in batch["cells"]],
              "hummingbird_fanout": fanout, "hummingbird_fanout_count": len(fanout),
              "readiness": False}

    if consumer_plan is not None:
        result["consumerPlan"] = consumer_plan
    print(json.dumps(result))
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as output:
            output.write(f"count={len(selected)}\n")
            for field in ("batch_index", "batch_count", "selection_count", "selection_digest", "source_revision"):
                output.write(f"{field}={result[field]}\n")
            for field in ("pending_cells", "pending_batches", "planned_batches"):
                output.write(f"{field}={json.dumps(result[field], separators=(',', ':'))}\n")
            fanout_matrix = json.dumps({"include": fanout}, separators=(",", ":"))
            output.write(f"hummingbird_fanout={fanout_matrix}\n")
            output.write(f"hummingbird_fanout_count={len(fanout)}\n")
            for index, matrix in enumerate(matrices):
                output.write(f"matrix_{index}={matrix}\n")
                # Shard occupancy drives each later build job's condition:
                # ">200 cells" stopped being the only reason a later shard
                # has work the moment continuations existed.
                output.write(f"count_{index}={len(shards[index])}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
