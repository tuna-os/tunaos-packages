"""Shell and build-system command construction with explicit escaping policy."""
from __future__ import annotations

import re
import shlex
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Any

from .errors import fail
from .model import (
    NormalizedRecipe,
    ensure_model,
    validate_environment_mapping,
)


class ShellSyntax(Enum):
    """Target command execution syntax and escaping policy."""

    POSIX_SHELL = "posix_shell"
    MAKE_RECIPE = "make_recipe"
    MAKE_ASSIGNMENT = "make_assignment"


def _raw_recipe(recipe: Mapping[str, Any] | NormalizedRecipe) -> Mapping[str, Any]:
    return recipe.raw if isinstance(recipe, NormalizedRecipe) else recipe


def build_option(
    recipe: Mapping[str, Any] | NormalizedRecipe, option: str, default: str
) -> str:
    """Return a string build option with fallback default."""
    raw = _raw_recipe(recipe)
    return str(raw.get("build", {}).get(option, default))


def cmake_options(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = _raw_recipe(recipe)
    options = raw.get("build", {}).get("cmake_options", [])
    if not isinstance(options, list) or not all(
        isinstance(option, str) and option.startswith("-D") for option in options
    ):
        fail("build.cmake_options must be a list of CMake -D options")
    return " ".join(options)


def meson_options_list(recipe: Mapping[str, Any] | NormalizedRecipe) -> list[str]:
    """Meson -D options as individual, unjoined items."""
    meson_options(recipe)
    return [str(item) for item in _raw_recipe(recipe).get("build", {}).get("meson_options", [])]


def meson_options(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = _raw_recipe(recipe)
    options = raw.get("build", {}).get("meson_options", [])
    if not isinstance(options, list) or not all(
        isinstance(option, str) and option.startswith("-D") for option in options
    ):
        fail("build.meson_options must be a list of Meson -D options")
    return " ".join(options)


def cmake_generator(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = _raw_recipe(recipe)
    generator = raw.get("build", {}).get("cmake_generator", "")
    if generator not in {"", "Ninja"}:
        fail("build.cmake_generator must be Ninja when set")
    return f"-G {generator}" if generator else ""


def debug_package_enabled(recipe: Mapping[str, Any] | NormalizedRecipe) -> bool:
    raw = _raw_recipe(recipe)
    enabled = raw.get("build", {}).get("debug_package", True)
    if not isinstance(enabled, bool):
        fail("build.debug_package must be a boolean")
    return enabled


def autoreconf_enabled(recipe: Mapping[str, Any] | NormalizedRecipe) -> bool:
    raw = _raw_recipe(recipe)
    enabled = raw.get("build", {}).get("autoreconf", False)
    if not isinstance(enabled, bool):
        fail("build.autoreconf must be a boolean")
    return enabled


def configure_options(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = _raw_recipe(recipe)
    options = raw.get("build", {}).get("configure_options", [])
    if not isinstance(options, list) or not all(
        isinstance(option, str) and option.startswith("--") for option in options
    ):
        fail("build.configure_options must be a list of configure -- options")
    return " ".join(options)


def cargo_options(recipe: Mapping[str, Any] | NormalizedRecipe) -> tuple[str, str, str]:
    """Return the Cargo workspace directory, package selector, and binary."""
    raw = _raw_recipe(recipe)
    return (
        build_option(raw, "working_directory", "."),
        build_option(raw, "cargo_package", ""),
        build_option(raw, "binary", str(raw["name"])),
    )


def cargo_lock_flag(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Return Cargo's lockfile enforcement flag for a recipe."""
    raw = _raw_recipe(recipe)
    locked = raw.get("build", {}).get("cargo_locked", True)
    if not isinstance(locked, bool):
        fail("build.cargo_locked must be a boolean")
    if not locked:
        reason = raw.get("build", {}).get("cargo_lock_reason", "")
        if not isinstance(reason, str) or not reason.strip():
            fail("build.cargo_locked=false requires build.cargo_lock_reason")
        return ""
    return " --locked"


def cargo_build_flags(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Return validated feature and offline flags for a Cargo source closure."""
    raw = _raw_recipe(recipe)
    build = raw.get("build", {})
    features = build.get("cargo_features", [])
    if not isinstance(features, list) or not all(
        isinstance(feature, str) and re.fullmatch(r"[A-Za-z0-9_./-]+", feature)
        for feature in features
    ):
        fail("build.cargo_features must be a list of Cargo feature names")
    no_default = build.get("cargo_no_default_features", False)
    offline = build.get("cargo_offline", False)
    if not isinstance(no_default, bool) or not isinstance(offline, bool):
        fail("build.cargo_no_default_features and build.cargo_offline must be booleans")
    return (
        (" --no-default-features" if no_default else "")
        + (f" --features {shlex.quote(','.join(features))}" if features else "")
        + (" --offline" if offline else "")
    )


def cargo_config_commands(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Render a reviewed Cargo source-replacement configuration when needed."""
    raw = _raw_recipe(recipe)
    config = raw.get("build", {}).get("cargo_config", "")
    if not isinstance(config, str):
        fail("build.cargo_config must be a string")
    if not config:
        return ""
    return f"mkdir -p .cargo\nprintf %s {shlex.quote(config)} > .cargo/config.toml"


def prepare_commands(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Return source-root preparation commands declared by a trusted recipe."""
    raw = _raw_recipe(recipe)
    commands = raw.get("build", {}).get("prepare", [])
    if not isinstance(commands, list) or not all(
        isinstance(command, str) and command.strip() for command in commands
    ):
        fail("build.prepare must be a list of non-empty commands")
    return "\n".join(commands)


def target_custom_commands(
    recipe: Mapping[str, Any] | NormalizedRecipe, key: str
) -> dict[str, list[str]]:
    """Validate and return `<build|install>.targets`: target -> commands."""
    raw = _raw_recipe(recipe)
    section = "build" if key == "build" else "install"
    overrides = raw.get(section, {}).get("targets", {})
    if not isinstance(overrides, dict):
        fail(f"{section}.targets must be a mapping of target to commands")
    if overrides and raw.get("build_system") != "custom":
        fail(f"{section}.targets is only rendered for build_system: custom")
    resolved: dict[str, list[str]] = {}
    for name, override in overrides.items():
        if name not in (raw.get("targets") or []):
            fail(f"{section}.targets names {name!r}, which the recipe does not enable")
        if not isinstance(override, dict) or set(override) != {"commands"}:
            fail(f"{section}.targets.{name} must be a mapping with only `commands`")
        commands = override["commands"]
        if (
            not isinstance(commands, list)
            or not commands
            or not all(isinstance(command, str) and command.strip() for command in commands)
        ):
            fail(f"{section}.targets.{name}.commands must be a non-empty list of commands")
        resolved[name] = commands
    return resolved


def custom_commands(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    key: str,
    destination_root: str = "",
    target: str | None = None,
) -> str:
    """Render reviewed commands for source projects with nonstandard tooling."""
    raw = _raw_recipe(recipe)
    block = raw.get("build" if key == "build" else "install", {})
    commands = block.get("commands", [])
    if (
        not isinstance(commands, list)
        or not commands
        or not all(isinstance(command, str) and command.strip() for command in commands)
    ):
        fail(f"{key}.commands must be a non-empty list of commands")
    extra = target_custom_commands(raw, key).get(target, []) if target else []
    ordered = [*extra, *commands] if key == "build" else [*commands, *extra]
    return "\n".join(command.replace("{destdir}", destination_root) for command in ordered)


def go_options(recipe: Mapping[str, Any] | NormalizedRecipe) -> tuple[str, str]:
    """Return validated Go build tag and linker-flag arguments."""
    raw = _raw_recipe(recipe)
    tags = raw.get("build", {}).get("go_tags", [])
    if not isinstance(tags, list) or not all(
        isinstance(tag, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", tag) for tag in tags
    ):
        fail("build.go_tags must be a list of Go build tags")
    ldflags = raw.get("build", {}).get("go_ldflags", [])
    if not isinstance(ldflags, list) or not all(
        isinstance(flag, str) and flag for flag in ldflags
    ):
        fail("build.go_ldflags must be a list of non-empty linker flags")
    tag_arg = f" -tags {shlex.quote(','.join(tags))}" if tags else ""
    ldflags_arg = f" -ldflags {shlex.quote(' '.join(ldflags))}" if ldflags else ""
    return tag_arg, ldflags_arg


def go_module_mode(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    raw = _raw_recipe(recipe)
    mode = raw.get("build", {}).get("go_module_mode", "readonly")
    if mode not in {"readonly", "vendor"}:
        fail("build.go_module_mode must be readonly or vendor")
    return mode


def go_build_command(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    binary: str,
    package: str,
    *,
    buildmode: str = "pie",
) -> str:
    """Render the portable Go build invocation for a recipe."""
    tags, ldflags = go_options(recipe)
    mode = f" -buildmode={buildmode}" if buildmode else ""
    return (
        f"go build{mode} -trimpath -mod={go_module_mode(recipe)}{tags}{ldflags} -o {binary} "
        f"{package}"
    )


def build_environment(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Return validated inline shell assignments declared by a recipe."""
    raw = _raw_recipe(recipe)
    validated = validate_environment_mapping(raw.get("build", {}).get("environment", {}))
    return " ".join(f"{name}={shlex.quote(value)}" for name, value in validated.items())


def with_build_environment(recipe: Mapping[str, Any] | NormalizedRecipe, command: str) -> str:
    environment = build_environment(recipe)
    return f"{environment} {command}" if environment else command


def environment_exports(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    syntax: ShellSyntax = ShellSyntax.POSIX_SHELL,
) -> str:
    """Format recipe build.environment exports for the destination syntax policy."""
    raw = _raw_recipe(recipe)
    validated = validate_environment_mapping(raw.get("build", {}).get("environment", {}))
    if syntax == ShellSyntax.MAKE_ASSIGNMENT:
        return "\n".join(
            f"export {name} := {value.replace('$', '$$')}" for name, value in validated.items()
        )
    if syntax == ShellSyntax.POSIX_SHELL:
        return "\n".join(
            f"export {name}={shlex.quote(value)}" for name, value in validated.items()
        )
    fail(f"unsupported environment export syntax: {syntax}")


def build_environment_exports(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Render POSIX shell exports for multi-command build steps."""
    return environment_exports(recipe, syntax=ShellSyntax.POSIX_SHELL)


def make_environment_exports(recipe: Mapping[str, Any] | NormalizedRecipe) -> str:
    """Render make `export` directives for debian/rules."""
    return environment_exports(recipe, syntax=ShellSyntax.MAKE_ASSIGNMENT)


def generated_file_content_argument(content: str) -> str:
    """Return a declared file's content as one-line `printf` arguments."""
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return " ".join(shlex.quote(line) for line in lines)


def apply_syntax_escaping(rendered: str, syntax: ShellSyntax) -> str:
    """Apply destination syntax escaping (e.g. Make `$` doubling) to shell text."""
    if syntax in (ShellSyntax.MAKE_RECIPE, ShellSyntax.MAKE_ASSIGNMENT):
        return rendered.replace("$", "$$")
    return rendered


def install_commands(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    destination_root: str,
    *,
    syntax: ShellSyntax = ShellSyntax.POSIX_SHELL,
) -> str:
    """Render install commands for declarative files and generated_files."""
    model = ensure_model(recipe)
    commands: list[str] = []
    for item in model.install.files:
        commands.append(
            f"install -Dm{item.mode} {item.source} {destination_root}/{item.destination}"
        )
    for item in model.install.generated_files:
        destination = f"{destination_root}/{item.destination}"
        commands.append(f"install -d {Path(destination).parent}")
        commands.append(
            f"printf '%s\\n' {generated_file_content_argument(item.content)} > {destination}"
        )
        commands.append(f"chmod {item.mode} {destination}")
    return apply_syntax_escaping("\n".join(commands), syntax)


def install_directories(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    destination_root: str,
    *,
    syntax: ShellSyntax = ShellSyntax.POSIX_SHELL,
    exclude_generated_debian: bool | None = None,
) -> str:
    """Render directory copy commands under the destination syntax policy."""
    model = ensure_model(recipe)
    skip_debian = (
        syntax == ShellSyntax.MAKE_RECIPE
        if exclude_generated_debian is None
        else exclude_generated_debian
    )
    commands: list[str] = []
    for item in model.install.directories:
        commands.append(f"install -d {destination_root}/{item.destination}")
        if skip_debian and item.source == ".":
            commands.append(
                'for entry in ./* ./.??*; do [ "$$entry" = "./debian" ] && continue; '
                '[ -e "$$entry" ] || continue; cp -a "$$entry" '
                f"{destination_root}/{item.destination}/; done"
            )
        else:
            commands.append(f"cp -a {item.source}/. {destination_root}/{item.destination}/")
    return "\n".join(commands)


def custom_build_steps(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    target: str | None = None,
) -> list[str]:
    """Return non-empty ordered shell segments for a `build_system: custom` build."""
    return list(
        filter(
            None,
            [
                prepare_commands(recipe),
                environment_exports(recipe, syntax=ShellSyntax.POSIX_SHELL),
                cargo_config_commands(recipe),
                custom_commands(recipe, "build", target=target),
            ],
        )
    )


def custom_build_script(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    *,
    target: str | None = None,
    separator: str = "\n",
) -> str:
    """Assemble the ordered shell steps for a `build_system: custom` build phase."""
    return separator.join(custom_build_steps(recipe, target=target))
