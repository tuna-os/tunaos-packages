"""Renderer protocol and format backend registry for Tideforge."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from .backends import DEB_BACKEND, EBUILD_BACKEND, PKGBUILD_BACKEND, RPM_BACKEND
from .errors import fail
from .model import NormalizedRecipe, ensure_model
from .targets import DEFAULT_ROOT, TargetSpec, load_target_specs


class RendererBackend(Protocol):
    """Contract implemented by every independent package-format backend."""

    format_name: str

    def validate_recipe(
        self,
        recipe: NormalizedRecipe,
        *,
        requested_targets: tuple[str, ...],
        targets: Mapping[str, TargetSpec],
        root: Path,
    ) -> None:
        """Run backend-specific validation for the recipe."""

    def render(
        self,
        recipe: NormalizedRecipe,
        target: TargetSpec,
        *,
        root: Path = DEFAULT_ROOT,
        targets_path: Path | None = None,
    ) -> Mapping[str, str]:
        """Render package metadata files as a relative-path -> content mapping."""


BACKENDS: dict[str, RendererBackend] = {
    backend.format_name: backend
    for backend in (RPM_BACKEND, DEB_BACKEND, PKGBUILD_BACKEND, EBUILD_BACKEND)
}


def render_for_target(
    recipe: Mapping[str, Any] | NormalizedRecipe,
    target: str,
    *,
    root: Path = DEFAULT_ROOT,
    targets_path: Path | None = None,
    backends: Mapping[str, RendererBackend] = BACKENDS,
) -> dict[str, str]:
    """Normalize a recipe for `target` and dispatch to the matching format backend."""
    model = ensure_model(recipe).for_target(target, targets_path=targets_path)
    target_spec = load_target_specs(targets_path)[target]
    backend = backends.get(target_spec.format)
    if backend is None:
        fail(f"{target}: renderer for {target_spec.format} is scaffold-only")
    return dict(
        backend.render(model, target_spec, root=root, targets_path=targets_path)
    )
