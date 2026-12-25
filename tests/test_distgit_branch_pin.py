"""Guards around `distgit_branch:` and `build_with:` (#1541).

tests/test_hummingbird_distgit_branch.py covers the f44 import itself.
"""
import importlib.util
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(tmp_path, *packages):
    """A build order with one tier per package."""
    path = tmp_path / "order.yml"
    path.write_text(yaml.safe_dump({"target": "t", "tiers": [
        {"name": f"tier-{index}", "packages": [package]}
        for index, package in enumerate(packages)]}))
    return path


def entry(name, **extra):
    return {"path": f"src/hummingbird/{name}", "distgit": name, **extra}


def test_two_different_pins_for_one_package_are_refused(tmp_path):
    importer = load("pin_importer", "import-fedora-distgit.py")
    order = write(tmp_path, entry("ffmpeg", distgit_branch="f44"),
                  entry("ffmpeg", distgit_branch="f43"))
    with pytest.raises(SystemExit, match="ffmpeg"):
        importer.branch_overrides(order)


@pytest.mark.parametrize("package", [
    {"path": "src/x", "distgit_branch": "f44"},
    entry("x", distgit_branch="--upload-pack=x"),
])
def test_the_schema_refuses_a_bad_pin(tmp_path, package):
    parser = load("pin_parser", "parse-build-order.py")
    with pytest.raises(jsonschema.ValidationError):
        parser.validate_manifest(write(tmp_path, package))


def test_the_distributed_workflow_passes_the_pins(tmp_path):
    generator = load("pin_generator", "generate-distributed-workflow.py")
    out = tmp_path / "workflow.yml"
    generator.generate_workflow(
        str(write(tmp_path, entry("ffmpeg", distgit_branch="f44"))), str(out))
    assert "--branches-from order.yml" in out.read_text()


def test_an_unknown_prerequisite_is_refused(tmp_path):
    planner = load("pin_planner", "plan-package-factory.py")
    write(tmp_path, entry("tool"), entry("ffmpeg", build_with=["nosuch"]))
    cell = {"id": "c", "family": "hummingbird-desktops", "canary_tiers": "tier-0",
            "manifest": "order.yml", "target": "t", "source_paths": []}
    with pytest.raises(ValueError, match="nosuch"):
        planner.package_bounded_cells(
            tmp_path, None, [cell], {"src/hummingbird/ffmpeg/x.spec"}, {})
