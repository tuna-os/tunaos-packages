"""A recipe edit builds the targets it reaches, not every target it declares.

PR #1456 changed one trixie dependency of cosmic-launcher and the gate built
13 cells. Eleven rendered exactly what main renders, and most of those were red
on main too (no published Alma compiler, an old icon theme on sid and Ubuntu),
so the gate could not pass and said nothing about the change.

The narrowing must fail toward building: anything not provably confined to
another target keeps the cell.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / "scripts" / "plan-package-factory.py"
RECIPE = "packages/demo/package.yaml"
BASE = """\
name: demo
build:
  environment_by_target: {el10: {A: '1'}}
sources: [{url: u, targets: [el10]}]
dependencies: {build: {common: [gcc], targets: {el10: [make], debian: [make]}}}
verify: {smoke: 'true', targets: {debian: {smoke: 'true'}}}
targets: [el10, debian]
"""
ALL = {"el10", "debian"}


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True, capture_output=True,
    )


@pytest.fixture
def root(tmp_path):
    (tmp_path / "manifests").mkdir()
    (tmp_path / "manifests/package-factory.yaml").write_text(
        "targets:\n"
        "  el10: {format: rpm, architectures: [x86_64], probe_image: example/el@sha256:abc}\n"
        "  debian: {format: deb, architectures: [amd64], probe_image: example/deb@sha256:def}\n"
    )
    (tmp_path / "manifests/package-builds.yaml").write_text("native_builds: []\n")
    for name in ("aaa", "demo"):
        (tmp_path / "packages" / name).mkdir(parents=True)
        (tmp_path / "packages" / name / "package.yaml").write_text(BASE.replace("demo", name))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def planned(root: Path, *changed: str) -> set[str]:
    """Targets the CLI plans for the demo recipe."""
    listing = root / "changed.txt"
    listing.write_text("\n".join(changed) + "\n")
    out = subprocess.run(
        [sys.executable, str(PLANNER), "--root", str(root), "--base", "HEAD",
         "--canary-common", "--changed-files", str(listing)],
        check=True, capture_output=True, text=True,
    )
    inventory = json.loads(out.stdout)["selection_inventory"]
    return {cell["target"] for cell in inventory if cell["package"] == "demo"}


def edit(root: Path, old: str, new: str) -> None:
    assert BASE.count(old) == 1
    (root / RECIPE).write_text(BASE.replace(old, new))


@pytest.mark.parametrize(
    ("old", "new", "targets"),
    [
        ("debian: [make]", "debian: [make, pkg-config]", {"debian"}),
        ("{el10: {A: '1'}}", "{el10: {A: '2'}}", {"el10"}),
        ("{debian: {smoke: 'true'}}", "{debian: {smoke: 'false'}}", {"debian"}),
        ("common: [gcc]", "common: [clang]", ALL),
        ("name: demo", "name: demo\nunknown_key: 1", ALL),
        # A source's target list is kept whole, so it counts for every target.
        ("targets: [el10]}", "targets: [el10, debian]}", ALL),
    ],
)
def test_only_the_targets_an_edit_reaches_are_planned(root, old, new, targets):
    edit(root, old, new)
    assert planned(root, RECIPE) == targets


def test_a_newly_declared_target_is_planned(root):
    (root / RECIPE).write_text(BASE.replace("targets: [el10, debian]", "targets: [el10]"))
    git(root, "commit", "-qam", "el10 only")
    (root / RECIPE).write_text(BASE)
    assert planned(root, RECIPE) == {"debian"}


def test_a_new_recipe_or_a_changed_sibling_file_builds_everything(root):
    edit(root, "debian: [make]", "debian: [make, pkg-config]")
    assert planned(root, RECIPE, "packages/demo/fix.patch") == ALL
    git(root, "rm", "-q", "--cached", RECIPE)
    git(root, "commit", "-qm", "drop")
    assert planned(root, RECIPE) == ALL


def test_a_shared_change_in_the_same_diff_keeps_the_narrowing(root):
    edit(root, "debian: [make]", "debian: [make, pkg-config]")
    assert planned(root, RECIPE, "scripts/tideforge.py") == {"debian"}


def test_an_edited_format_adapter_still_builds_the_changed_recipe(root):
    edit(root, "debian: [make]", "debian: [make, pkg-config]")
    shared = "scripts/tideforge.py"
    assert planned(root, RECIPE, shared, "scripts/tideforge_compiler/backends/rpm.py") == ALL
