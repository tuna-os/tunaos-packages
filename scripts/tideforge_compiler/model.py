"""Normalized, immutable recipe data model for the Tideforge compiler."""
from __future__ import annotations

import copy
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .errors import fail
from .targets import load_targets, target_dependencies, target_runtime_dependencies

VALID_BUILD_SYSTEMS = frozenset(
    {"meson", "autotools", "cmake", "cargo", "go", "data", "custom", "python"}
)
DIST_GIT_RAW_REF = re.compile(r"https://src\.fedoraproject\.org/rpms/[^/]+/raw/([^/]+)/f/")
# One upstream version, rendered verbatim as RPM `Version:` and Debian
# upstream_version. A prerelease is written the way both of those already
# sort it below the final release: a `~` before an alphabetic identifier
# (`1.0.0~beta.1 < 1.0.0`). No `-` (RPM/Debian revision separator), `_`
# (invalid in Debian) or `:` (epoch).
RECIPE_VERSION = re.compile(r"[0-9][0-9A-Za-z.+]*(?:~[A-Za-z][0-9A-Za-z.+]*)?")
_ENV_KEY_RE = re.compile(r"[A-Z_][A-Z0-9_]*")


def _empty_mapping() -> Mapping[str, Any]:
    return MappingProxyType({})


def _freeze_mapping(mapping: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not mapping:
        return MappingProxyType({})
    return MappingProxyType(dict(mapping))


def _freeze_str_tuple(items: Any) -> tuple[str, ...]:
    if not isinstance(items, Sequence) or isinstance(items, str | bytes):
        return ()
    return tuple(str(item) for item in items)


def validate_environment_mapping(environment: Any) -> dict[str, str]:
    """Validate and return uppercase shell environment variable mappings."""
    if not isinstance(environment, Mapping):
        fail("build.environment must be a mapping")
    validated: dict[str, str] = {}
    for name, value in environment.items():
        if not isinstance(name, str) or not _ENV_KEY_RE.fullmatch(name):
            fail("build.environment keys must be uppercase shell variable names")
        if not isinstance(value, str):
            fail("build.environment values must be strings")
        validated[name] = value
    return validated


def source_filename(source: Mapping[str, Any] | SourceEntry, index: int = 0) -> str:
    """Resolve and validate the plain local filename for a source entry."""
    if isinstance(source, SourceEntry):
        filename = source.filename
        if not filename and source.url:
            filename = Path(source.url.split("?", 1)[0]).name
    else:
        filename = source.get("filename")
        if filename is None:
            filename = Path(str(source["url"]).split("?", 1)[0]).name
    if not isinstance(filename, str) or not filename or Path(filename).name != filename:
        fail("source.filename must be a plain filename")
    return filename


@dataclass(frozen=True)
class SourceEntry:
    """One primary or auxiliary source archive/file declared by a recipe."""

    url: str
    sha256: str
    filename: str | None
    directory: str | None = None
    destination: str | None = None
    extract: bool = True
    strip_components: int = 1
    targets: tuple[str, ...] | None = None
    raw: Mapping[str, Any] = field(default_factory=_empty_mapping)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> SourceEntry:
        raw_targets = data.get("targets")
        targets = (
            tuple(str(item) for item in raw_targets)
            if isinstance(raw_targets, list)
            else None
        )
        return cls(
            url=str(data.get("url", "")),
            sha256=str(data.get("sha256", "")),
            filename=data.get("filename"),
            directory=data.get("directory"),
            destination=data.get("destination"),
            extract=data.get("extract", True),
            strip_components=data.get("strip_components", 1),
            targets=targets,
            raw=_freeze_mapping(data),
        )

    def resolved_filename(self, index: int = 0) -> str:
        return source_filename(self.raw or self, index)

    def matches_target(self, target: str | None) -> bool:
        if target is None or "targets" not in self.raw:
            return True
        if self.targets is None:
            return False
        return target in self.targets

    def to_dict(self) -> dict[str, Any]:
        return dict(self.raw)


@dataclass(frozen=True)
class InstallFile:
    source: str
    destination: str
    mode: str = "0644"


@dataclass(frozen=True)
class InstallDirectory:
    source: str
    destination: str


@dataclass(frozen=True)
class GeneratedFile:
    destination: str
    content: str
    mode: str = "0644"


@dataclass(frozen=True)
class InstallSpec:
    """Normalized declarative install artifacts and custom install commands."""

    files: tuple[InstallFile, ...] = ()
    directories: tuple[InstallDirectory, ...] = ()
    generated_files: tuple[GeneratedFile, ...] = ()
    commands: tuple[str, ...] = ()
    targets: Mapping[str, Mapping[str, Any]] = field(default_factory=_empty_mapping)
    has_explicit_install: bool = False
    raw: Mapping[str, Any] = field(default_factory=_empty_mapping)

    @classmethod
    def from_mapping(cls, data: Any) -> InstallSpec:
        if not isinstance(data, Mapping) or not data:
            return cls(has_explicit_install=bool(data))
        files = tuple(
            InstallFile(
                source=item["source"],
                destination=item["destination"],
                mode=str(item.get("mode", "0644")),
            )
            for item in (data.get("files") or ())
            if isinstance(item, Mapping) and "source" in item and "destination" in item
        )
        directories = tuple(
            InstallDirectory(source=item["source"], destination=item["destination"])
            for item in (data.get("directories") or ())
            if isinstance(item, Mapping) and "source" in item and "destination" in item
        )
        generated = tuple(
            GeneratedFile(
                destination=item["destination"],
                content=item["content"],
                mode=str(item.get("mode", "0644")),
            )
            for item in (data.get("generated_files") or ())
            if isinstance(item, Mapping) and "destination" in item and "content" in item
        )
        commands = _freeze_str_tuple(data.get("commands"))
        targets = (
            _freeze_mapping(data.get("targets"))
            if isinstance(data.get("targets"), Mapping)
            else MappingProxyType({})
        )
        return cls(
            files=files,
            directories=directories,
            generated_files=generated,
            commands=commands,
            targets=targets,
            has_explicit_install=bool(data),
            raw=_freeze_mapping(data),
        )


@dataclass(frozen=True)
class BuildSpec:
    """Normalized build configuration for one recipe."""

    working_directory: str = "."
    prepare: tuple[str, ...] = ()
    environment: Mapping[str, str] = field(default_factory=_empty_mapping)
    environment_by_target: Mapping[str, Any] = field(default_factory=_empty_mapping)
    cmake_options: tuple[str, ...] = ()
    cmake_generator: str = ""
    meson_options: tuple[str, ...] = ()
    autoreconf: bool = False
    configure_options: tuple[str, ...] = ()
    cargo_package: str = ""
    cargo_locked: bool = True
    cargo_lock_reason: str = ""
    cargo_features: tuple[str, ...] = ()
    cargo_no_default_features: bool = False
    cargo_offline: bool = False
    cargo_config: str = ""
    go_package: str = "."
    go_tags: tuple[str, ...] = ()
    go_ldflags: tuple[str, ...] = ()
    go_module_mode: str = "readonly"
    binary: str = ""
    debug_package: bool = True
    rust_version: str = ""
    commands: tuple[str, ...] = ()
    targets: Mapping[str, Any] = field(default_factory=_empty_mapping)
    raw: Mapping[str, Any] = field(default_factory=_empty_mapping)

    @classmethod
    def from_mapping(cls, data: Any, *, package_name: str = "") -> BuildSpec:
        if not isinstance(data, Mapping):
            return cls(binary=package_name)
        env = data.get("environment")
        frozen_env = (
            MappingProxyType(dict(env))
            if isinstance(env, Mapping)
            else MappingProxyType({})
        )
        env_by_target = data.get("environment_by_target")
        frozen_env_by_target = (
            MappingProxyType(dict(env_by_target))
            if isinstance(env_by_target, Mapping)
            else MappingProxyType({})
        )
        targets = data.get("targets")
        frozen_targets = (
            MappingProxyType(dict(targets))
            if isinstance(targets, Mapping)
            else MappingProxyType({})
        )
        return cls(
            working_directory=str(data.get("working_directory", ".")),
            prepare=_freeze_str_tuple(data.get("prepare")),
            environment=frozen_env,
            environment_by_target=frozen_env_by_target,
            cmake_options=_freeze_str_tuple(data.get("cmake_options")),
            cmake_generator=str(data.get("cmake_generator", "")),
            meson_options=_freeze_str_tuple(data.get("meson_options")),
            autoreconf=bool(data.get("autoreconf", False)),
            configure_options=_freeze_str_tuple(data.get("configure_options")),
            cargo_package=str(data.get("cargo_package", "")),
            cargo_locked=bool(data.get("cargo_locked", True)),
            cargo_lock_reason=str(data.get("cargo_lock_reason", "")),
            cargo_features=_freeze_str_tuple(data.get("cargo_features")),
            cargo_no_default_features=bool(data.get("cargo_no_default_features", False)),
            cargo_offline=bool(data.get("cargo_offline", False)),
            cargo_config=str(data.get("cargo_config", "")),
            go_package=str(data.get("go_package", ".")),
            go_tags=_freeze_str_tuple(data.get("go_tags")),
            go_ldflags=_freeze_str_tuple(data.get("go_ldflags")),
            go_module_mode=str(data.get("go_module_mode", "readonly")),
            binary=str(data.get("binary", package_name)),
            debug_package=bool(data.get("debug_package", True)),
            rust_version=str(data.get("rust_version", "")),
            commands=_freeze_str_tuple(data.get("commands")),
            targets=frozen_targets,
            raw=_freeze_mapping(data),
        )


@dataclass(frozen=True)
class DependencySpec:
    """Normalized build and runtime dependencies."""

    build_common: tuple[str, ...] = ()
    build_capabilities: tuple[str, ...] = ()
    build_targets: Mapping[str, tuple[str, ...]] = field(default_factory=_empty_mapping)
    runtime_common: tuple[str, ...] = ()
    runtime_capabilities: tuple[str, ...] = ()
    runtime_targets: Mapping[str, tuple[str, ...]] = field(default_factory=_empty_mapping)

    @classmethod
    def from_mapping(cls, data: Any) -> DependencySpec:
        if not isinstance(data, Mapping):
            return cls()
        build = data.get("build") or {}
        runtime = data.get("runtime") or {}
        return cls(
            build_common=_freeze_str_tuple(build.get("common")),
            build_capabilities=_freeze_str_tuple(build.get("capabilities")),
            build_targets=MappingProxyType(
                {
                    str(k): _freeze_str_tuple(v)
                    for k, v in (build.get("targets") or {}).items()
                }
            ),
            runtime_common=_freeze_str_tuple(runtime.get("common")),
            runtime_capabilities=_freeze_str_tuple(runtime.get("capabilities")),
            runtime_targets=MappingProxyType(
                {
                    str(k): _freeze_str_tuple(v)
                    for k, v in (runtime.get("targets") or {}).items()
                }
            ),
        )


@dataclass(frozen=True)
class VerifySpec:
    """Normalized post-install verification metadata."""

    smoke: str | None
    install_name: str
    targets: Mapping[str, Mapping[str, Any]]
    artifact: Mapping[str, Any] | None

    @classmethod
    def from_mapping(cls, data: Any, *, default_install_name: str) -> VerifySpec | None:
        if not isinstance(data, Mapping):
            return None
        targets_map: dict[str, Mapping[str, Any]] = {}
        raw_targets = data.get("targets") or {}
        if isinstance(raw_targets, Mapping):
            for name, override in raw_targets.items():
                if isinstance(override, Mapping):
                    values: dict[str, Any] = {}
                    for key in ("smoke", "smoke_append", "install_name"):
                        if key in override:
                            values[key] = override[key]
                    if "deferred_runtime_dependencies" in override:
                        values["deferred_runtime_dependencies"] = _freeze_str_tuple(
                            override["deferred_runtime_dependencies"]
                        )
                    targets_map[str(name)] = MappingProxyType(values)
        artifact = data.get("artifact")
        return cls(
            smoke=data.get("smoke"),
            install_name=str(data.get("install_name", default_install_name)),
            targets=MappingProxyType(targets_map),
            artifact=_freeze_mapping(artifact) if isinstance(artifact, Mapping) else None,
        )

    def resolve(self, target: str, *, default_name: str) -> dict[str, Any]:
        resolved: dict[str, Any] = {
            "smoke": self.smoke,
            "install_name": self.install_name or default_name,
        }
        resolved.update(self.targets.get(target, {}))
        return _append_smoke(resolved)


@dataclass(frozen=True)
class NormalizedRecipe:
    """Immutable, normalized representation of a Tideforge package recipe."""

    schema: int | None
    name: str
    version: str
    release: int | str
    summary: str
    description: str
    license: str
    primary_source: SourceEntry | None
    auxiliary_sources: tuple[SourceEntry, ...]
    build_system: str
    build: BuildSpec
    install: InstallSpec
    dependencies: DependencySpec
    provides: tuple[str, ...]
    common_files: tuple[str, ...]
    targets: tuple[str, ...]
    outputs: Mapping[str, Any]
    verify: VerifySpec | None
    raw: Mapping[str, Any]

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> NormalizedRecipe:
        """Build an immutable NormalizedRecipe from a raw recipe mapping."""
        name = str(data.get("name", ""))
        raw_source = data.get("source")
        primary_source = (
            SourceEntry.from_mapping(raw_source) if isinstance(raw_source, Mapping) else None
        )
        raw_sources = data.get("sources", ())
        aux: list[SourceEntry] = []
        if isinstance(raw_sources, list):
            for item in raw_sources:
                if isinstance(item, Mapping):
                    aux.append(SourceEntry.from_mapping(item))
        provides_raw = data.get("provides") or ()
        if isinstance(provides_raw, str):
            provides = (provides_raw,)
        elif isinstance(provides_raw, Sequence):
            provides = tuple(str(item) for item in provides_raw)
        else:
            provides = ()
        files_block = data.get("files") or {}
        common_files = _freeze_str_tuple(
            files_block.get("common") if isinstance(files_block, Mapping) else ()
        )
        targets_raw = data.get("targets")
        targets_tuple = (
            tuple(str(item) for item in targets_raw)
            if isinstance(targets_raw, Sequence) and not isinstance(targets_raw, str | bytes)
            else ()
        )
        outputs_raw = data.get("outputs")
        outputs_frozen = (
            _freeze_mapping(outputs_raw)
            if isinstance(outputs_raw, Mapping)
            else MappingProxyType({})
        )
        return cls(
            schema=data.get("schema"),
            name=name,
            version=str(data.get("version", "")),
            release=data.get("release", 1),
            summary=str(data.get("summary", "")),
            description=str(data.get("description", "")),
            license=str(data.get("license", "")),
            primary_source=primary_source,
            auxiliary_sources=tuple(aux),
            build_system=str(data.get("build_system", "")),
            build=BuildSpec.from_mapping(data.get("build"), package_name=name),
            install=InstallSpec.from_mapping(data.get("install")),
            dependencies=DependencySpec.from_mapping(data.get("dependencies")),
            provides=provides,
            common_files=common_files,
            targets=targets_tuple,
            outputs=outputs_frozen,
            verify=VerifySpec.from_mapping(data.get("verify"), default_install_name=name),
            raw=_freeze_mapping(data),
        )

    def for_target(
        self, target: str | None, *, targets_path: Path | None = None
    ) -> NormalizedRecipe:
        """Return a copy with target-specific build environment merged in."""
        merged_dict = target_recipe(dict(self.raw), target, targets_path=targets_path)
        if merged_dict is self.raw or merged_dict == self.raw:
            return self
        return NormalizedRecipe.from_mapping(merged_dict)

    def with_cleared_environment(self) -> NormalizedRecipe:
        """Return a copy with build.environment cleared (used by Alma policy injection)."""
        new_raw = copy.deepcopy(dict(self.raw))
        new_raw.setdefault("build", {})["environment"] = {}
        new_build_raw = dict(self.build.raw)
        new_build_raw["environment"] = {}
        new_build = replace(
            self.build,
            environment=MappingProxyType({}),
            raw=MappingProxyType(new_build_raw),
        )
        return replace(self, build=new_build, raw=MappingProxyType(new_raw))

    def sources_for_target(self, target: str | None = None) -> list[dict[str, Any]]:
        """Return raw source dicts (primary + target-matching auxiliary sources)."""
        return source_entries(self.raw, target)

    def build_dependencies(
        self, target: str, *, targets_path: Path | None = None
    ) -> list[str]:
        return target_dependencies(self, target, targets_path=targets_path)

    def runtime_dependencies(
        self, target: str, *, targets_path: Path | None = None
    ) -> list[str]:
        return target_runtime_dependencies(self, target, targets_path=targets_path)

    def verify_metadata(self, target: str) -> dict[str, Any]:
        return verify_metadata(self.raw, target)


def ensure_model(recipe: Mapping[str, Any] | NormalizedRecipe) -> NormalizedRecipe:
    """Coerce a raw recipe dict or NormalizedRecipe into a NormalizedRecipe."""
    if isinstance(recipe, NormalizedRecipe):
        return recipe
    return NormalizedRecipe.from_mapping(recipe)


def source_entries(
    recipe: Mapping[str, Any] | NormalizedRecipe, target: str | None = None
) -> list[dict[str, Any]]:
    """Return the primary source followed by pinned auxiliary source trees."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    entries = [dict(raw["source"])]
    extras = raw.get("sources", [])
    if not isinstance(extras, list):
        fail("sources must be a list")
    entries.extend(
        dict(item) if isinstance(item, dict) else item
        for item in extras
        if target is None
        or not isinstance(item, dict)
        or "targets" not in item
        or target in item["targets"]
    )
    return entries


def target_recipe(
    recipe: Mapping[str, Any],
    target: str | None,
    *,
    targets_path: Path | None = None,
) -> dict[str, Any]:
    """Merge authored target environment before native compiler policy."""
    mapping = recipe.get("build", {}).get("environment_by_target", {})
    if not isinstance(mapping, dict):
        fail("build.environment_by_target must be a mapping")
    if mapping:
        known = load_targets(targets_path)
        for name, environment in mapping.items():
            if (
                not isinstance(name, str)
                or name not in known
                or name not in recipe.get("targets", [])
            ):
                fail("build.environment_by_target declares an unknown or unsupported target")
            validate_environment_mapping(environment)
    files = recipe.get("files")
    by_target = files.get("targets") if isinstance(files, dict) else None
    if not mapping and not by_target:
        return dict(recipe) if not isinstance(recipe, dict) else recipe
    result = copy.deepcopy(dict(recipe))
    if mapping:
        build = result.setdefault("build", {})
        build.pop("environment_by_target", None)
        environment = dict(build.get("environment", {}))
        environment.update(mapping.get(target, {}))
        build["environment"] = environment
    if by_target:
        # Paths only some targets ship join files.common for those targets.
        merged = result["files"]
        merged.pop("targets")
        merged["common"] = [*merged.get("common", []), *by_target.get(target, [])]
    return result


def provides_entries(recipe: Mapping[str, Any] | NormalizedRecipe) -> list[str]:
    """Return declared package provides aliases."""
    if isinstance(recipe, NormalizedRecipe):
        return list(recipe.provides)
    provides = recipe.get("provides") or []
    if isinstance(provides, str):
        provides = [provides]
    return [str(item) for item in provides]


def _append_smoke(resolved: dict[str, Any]) -> dict[str, Any]:
    """Fold a target's `smoke_append` checks into its smoke, joined with `&&`."""
    extra = resolved.pop("smoke_append", None)
    if extra:
        resolved["smoke"] = f"{resolved['smoke']}\n&& {extra}" if resolved.get("smoke") else extra
    return resolved


def verify_metadata(
    recipe: Mapping[str, Any] | NormalizedRecipe, target: str
) -> dict[str, Any]:
    """Return how this recipe proves itself installed, for one target."""
    if isinstance(recipe, NormalizedRecipe):
        if recipe.verify is None:
            return {"smoke": None, "install_name": recipe.name}
        return recipe.verify.resolve(target, default_name=recipe.name)
    block = recipe.get("verify") or {}
    resolved: dict[str, Any] = {
        "smoke": block.get("smoke"),
        "install_name": block.get("install_name", recipe["name"]),
    }
    resolved.update(
        {
            key: value
            for key, value in (block.get("targets") or {}).get(target, {}).items()
            if key in {"smoke", "smoke_append", "install_name", "deferred_runtime_dependencies"}
        }
    )
    return _append_smoke(resolved)


def portable_payload_contract(
    recipe: Mapping[str, Any] | NormalizedRecipe,
) -> dict[str, str] | None:
    """Detect recipes the handler can safely build independently of a distro."""
    raw = recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe
    outputs = raw.get("outputs", {})
    if len(outputs.get("deb", {}).get("packages", [])) > 1 or outputs.get("rpm", {}).get(
        "subpackages"
    ):
        return None
    if raw.get("build_system") == "data":
        return {"mode": "portable-payload", "architecture": "noarch"}
    if raw.get("build_system") == "go":
        environment = raw.get("build", {}).get("environment", {})
        if str(environment.get("CGO_ENABLED", "0")) != "0":
            return None
        return {
            "mode": "portable-payload",
            "architecture": "per-arch",
            "probe": "fully-static-elf",
        }
    return None
