"""A build-order entry can pin the dist-git branch it is imported from (#1541).

The Hummingbird chain imports from Rawhide, but Rawhide's ffmpeg is 9.0 and
changes every soname, so ffmpeg is rebuilt from f44.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


importer = load("pin_importer", "import-fedora-distgit.py")


def run_import(tmp_path, monkeypatch, *argv):
    """main() with a stub clone; returns {package: branch cloned}."""
    cloned = {}

    def clone(package, branch, checkout, *args, **kwargs):
        cloned[package] = branch
        checkout.mkdir(parents=True)
        (checkout / f"{package}.spec").write_text("Release: 1%{?dist}\n")
        return subprocess.CompletedProcess([], 0, "", "")

    real_run = subprocess.run
    monkeypatch.setattr(importer, "clone_with_retry", clone)
    monkeypatch.setattr(
        importer.subprocess, "run",
        lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 0, "0" * 40, "")
        if "rev-parse" in cmd else real_run(cmd, *a, **k))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["import", *argv, "--branch", "rawhide",
                                      "--state", "state.json"])
    importer.main()
    state = json.loads((tmp_path / "state.json").read_text())
    assert {name: entry["branch"] for name, entry in state.items()} == cloned
    return cloned


@pytest.fixture
def order(tmp_path):
    path = tmp_path / "order.yml"
    path.write_text(yaml.safe_dump({"target": "t", "tiers": [{"name": "one", "packages": [
        {"path": "src/hummingbird/ffmpeg", "distgit": "ffmpeg", "distgit_branch": "f44"},
        {"path": "src/hummingbird/satyr", "distgit": "satyr"}]}]}))
    return path


@pytest.mark.parametrize("argv", [
    ["--build-order", "order.yml"],
    ["--package", "ffmpeg", "--package", "satyr", "--pins-from", "order.yml"],
])
def test_the_pin_overrides_branch_for_that_package_only(tmp_path, monkeypatch, order, argv):
    assert run_import(tmp_path, monkeypatch, *argv) == {"ffmpeg": "f44", "satyr": "rawhide"}


def test_the_real_order_pins_ffmpeg_to_f44(tmp_path, monkeypatch):
    assert run_import(tmp_path, monkeypatch, "--package", "ffmpeg", "--package", "satyr",
                      "--pins-from", str(ORDER)) == {"ffmpeg": "f44", "satyr": "rawhide"}


def test_two_different_pins_for_one_package_are_refused(tmp_path):
    path = tmp_path / "order.yml"
    entry = {"path": "src/hummingbird/ffmpeg", "distgit": "ffmpeg"}
    path.write_text(yaml.safe_dump({"tiers": [
        {"name": "a", "packages": [{**entry, "distgit_branch": "f44"}]},
        {"name": "b", "packages": [{**entry, "distgit_branch": "f43"}]}]}))
    with pytest.raises(SystemExit, match="ffmpeg"):
        importer.distgit_pins(path)


@pytest.mark.parametrize("package", [
    {"path": "src/x", "distgit_branch": "f44"},
    {"path": "src/x", "distgit": "x", "distgit_branch": "--upload-pack=x"},
])
def test_the_schema_refuses_a_bad_pin(tmp_path, package):
    parser = load("pin_parser", "parse-build-order.py")
    path = tmp_path / "order.yml"
    path.write_text(yaml.safe_dump(
        {"target": "t", "tiers": [{"name": "a", "packages": [package]}]}))
    with pytest.raises(jsonschema.ValidationError):
        parser.validate_manifest(path)


def test_a_regenerated_order_keeps_the_pin(tmp_path):
    gap = load("pin_gap", "gap_engine.py")
    catalog = yaml.safe_load(CATALOG.read_text())
    report = {"measured_at": "x", "target_index": {"primary_sha256": "a" * 64},
              "reference_index": {"primary_sha256": "b" * 64}, "desktops": {}}
    out = tmp_path / "order.yml"
    gap.emit_build_order(out, catalog, [["ffmpeg", "flite"]], [["ffmpeg"]], report, ROOT)
    entries = {p["distgit"]: p for t in yaml.safe_load(out.read_text())["tiers"]
               for p in t["packages"] if "distgit" in p}
    assert entries["ffmpeg"]["distgit_branch"] == "f44"
    assert entries["ffmpeg"]["bootstrap"] is True
    assert "distgit_branch" not in entries["flite"]


def test_the_distributed_workflow_passes_the_pins(tmp_path, order):
    generator = load("pin_generator", "generate-distributed-workflow.py")
    out = tmp_path / "workflow.yml"
    generator.generate_workflow(str(order), str(out))
    assert "--pins-from order.yml" in out.read_text()
