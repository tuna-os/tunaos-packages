"""Publication preparation preserves authenticated inputs and inactive scope."""

import copy
import hashlib
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "packaging/tiny-dfr/input-contract.json"
SCRIPT = ROOT / "scripts/prepare-tiny-dfr-publication-ci.sh"


def test_pending_recipe_binds_actual_ci_capture_and_offline_native_build():
    receipt = json.loads(CONTRACT.read_text())
    recipe = yaml.safe_load((ROOT / "packaging/tiny-dfr/package.yaml").read_text())
    assert receipt["producer"]["runId"] == 38085707264
    assert receipt["producer"]["sourceRevision"] == "dd0c94685ca05e6232e8e85bc210713c66768155"
    assert recipe["source"]["sha256"] == receipt["artifacts"]["tiny-dfr-source.tar.gz"]["sha256"]
    assert recipe["source"]["url"] == receipt["upstream"]["url"]
    assert recipe["sources"][0]["sha256"] == receipt["artifacts"]["tiny-dfr-vendor.tar.gz"]["sha256"]
    assert recipe["license"] == "MIT AND Apache-2.0"
    assert "cargo build --release --locked --offline" in recipe["build"]["commands"]
    assert recipe["targets"] == ["opensuse-tumbleweed"]
    assert not (ROOT / "packages/tiny-dfr/package.yaml").exists()
    assert receipt["readiness"] is False
    assert receipt["target"]["cpuCompatibilityVerified"] is False


PINNED_ARTIFACTS = (
    "tiny-dfr-source.tar.gz", "tiny-dfr-vendor.tar.gz", "vendor-config.toml", "Cargo.lock",
    "LICENSE", "LICENSE.material", "cargo-metadata.json",
)
RECORDED_ARTIFACTS = (
    "native-rpm-inventory.tsv", "native-repositories.txt", "rustc.txt", "cargo.txt", "gcc.txt",
    "native-optflags.txt", "native-library-versions.txt",
)


def record(data):
    return {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


@pytest.fixture
def gate(tmp_path):
    """The reviewed contract with small artifacts, and a fresh capture equal to it."""
    assets = tmp_path / "publication/assets"
    assets.mkdir(parents=True)
    expected = json.loads(CONTRACT.read_text())
    for name in expected["artifacts"]:
        data = f"fixture {name}".encode()
        (assets / name).write_bytes(data)
        expected["artifacts"][name] = record(data)
    captured = copy.deepcopy(expected)
    captured["producer"].update(runId=10, runAttempt=1, sourceRevision="a" * 40)
    drift = assets.parent / "environment-drift.json"

    def recapture(name, data):
        (assets / name).write_bytes(data)
        captured["artifacts"][name] = record(data)

    def run():
        body = re.search(r"<<'PY'\n(.*?)\nPY", SCRIPT.read_text(), re.S)[1]
        contract = tmp_path / "packaging/tiny-dfr/input-contract.json"
        contract.parent.mkdir(parents=True)
        contract.write_text(json.dumps(expected))
        (assets / "input-contract.json").write_text(json.dumps(captured))
        return subprocess.run(
            ["python3", "-c", body, str(assets), "10", "1", "a" * 40, str(drift)],
            cwd=tmp_path, text=True, capture_output=True)

    return SimpleNamespace(assets=assets, expected=expected, captured=captured, drift=drift,
                           recapture=recapture, run=run)


def test_every_reviewed_artifact_is_either_pinned_or_recorded():
    artifacts = json.loads(CONTRACT.read_text())["artifacts"]
    assert set(artifacts) == {*PINNED_ARTIFACTS, *RECORDED_ARTIFACTS}


@pytest.mark.parametrize(
    "problem", [None, "digest", "size", "symlink", "missing", "path", "readiness", "cpu"]
)
def test_receipt_artifact_gate_real_filesystem(gate, problem):
    name = "tiny-dfr-source.tar.gz"
    artifact = gate.assets / name
    message = ""
    if problem == "digest":
        artifact.write_bytes(b"x" * artifact.stat().st_size)
        message = "digest/size mismatch: " + name
    elif problem == "size":
        for receipt in (gate.expected, gate.captured):
            receipt["artifacts"][name]["size"] += 1
        message = "digest/size mismatch: " + name
    elif problem == "symlink":
        other = gate.assets.parent / "outside"
        artifact.rename(other)
        artifact.symlink_to(other)
        message = "missing or symlink source artifact: " + name
    elif problem == "missing":
        artifact.unlink()
        message = "missing or symlink source artifact: " + name
    elif problem == "path":
        for receipt in (gate.expected, gate.captured):
            receipt["artifacts"]["../outside"] = receipt["artifacts"].pop(name)
        message = "unsafe artifact path"
    elif problem == "readiness":
        gate.expected["readiness"] = gate.captured["readiness"] = True
        message = "cannot assert package or CPU readiness"
    elif problem == "cpu":
        for receipt in (gate.expected, gate.captured):
            receipt["target"]["cpuCompatibilityVerified"] = True
        message = "cannot assert package or CPU readiness"
    result = gate.run()
    assert (result.returncode == 0) is (problem is None), result.stderr
    assert message in result.stderr


@pytest.mark.parametrize("field", ["childDigest", "configDigest"])
def test_base_image_drift_passes_and_is_recorded(gate, field):
    gate.captured["base"][field] = "sha256:" + "b" * 64
    result = gate.run()
    assert result.returncode == 0, result.stderr
    assert json.loads(gate.drift.read_text())[f"base.{field}"] == {
        "expected": gate.expected["base"][field], "captured": "sha256:" + "b" * 64,
        "changed": True,
    }


@pytest.mark.parametrize("name", RECORDED_ARTIFACTS)
def test_toolchain_drift_passes_and_is_recorded(gate, name):
    gate.recapture(name, b"captured from a much newer Tumbleweed snapshot")
    result = gate.run()
    assert result.returncode == 0, result.stderr
    drift = json.loads(gate.drift.read_text())
    assert drift[f"artifacts.{name}.sha256"] == {
        "expected": gate.expected["artifacts"][name]["sha256"],
        "captured": gate.captured["artifacts"][name]["sha256"], "changed": True,
    }
    assert {path for path, entry in drift.items() if entry["changed"]} == {
        f"artifacts.{name}.sha256", f"artifacts.{name}.size"}


def test_recorded_artifact_must_still_match_its_own_receipt(gate):
    (gate.assets / "rustc.txt").write_bytes(b"not what was captured")
    result = gate.run()
    assert result.returncode != 0
    assert "digest/size mismatch: rustc.txt" in result.stderr


@pytest.mark.parametrize("name", PINNED_ARTIFACTS)
def test_pinned_artifact_drift_fails_and_names_the_field(gate, name):
    gate.recapture(name, b"unreviewed content")
    result = gate.run()
    assert result.returncode != 0
    assert f"artifacts.{name}.sha256" in result.stderr


@pytest.mark.parametrize("path, value", [
    ("schema", 2),
    ("scope", "other"),
    ("readiness", True),
    ("upstream.commit", "c" * 40),
    ("upstream.version", "9.9"),
    ("target.cpuPolicy", "armv8.5-a"),
    ("producer.repository", "fork/tunaos-packages"),
    ("producer.runId", 11),
    ("producer.runAttempt", 2),
    ("producer.sourceRevision", "d" * 40),
    ("extra", "different unreviewed producer"),
    ("base.extra", "unreviewed"),
])
def test_pinned_field_mismatch_fails_and_names_only_that_field(gate, path, value):
    *parents, leaf = path.split(".")
    node = gate.captured
    for parent in parents:
        node = node[parent]
    node[leaf] = value
    gate.captured["base"]["childDigest"] = "sha256:" + "b" * 64
    result = gate.run()
    assert result.returncode != 0
    assert f"{path}: " in result.stderr
    assert "base.childDigest" not in result.stderr


@pytest.mark.parametrize("name", ["tiny-dfr-vendor.tar.gz", "rustc.txt"])
def test_missing_artifact_key_fails(gate, name):
    del gate.captured["artifacts"][name]
    result = gate.run()
    assert result.returncode != 0
    assert f"artifacts.{name}.sha256" in result.stderr


def test_extra_artifact_key_fails(gate):
    gate.recapture("extra.txt", b"unreviewed")
    result = gate.run()
    assert result.returncode != 0
    assert "artifacts.extra.txt.sha256" in result.stderr


def test_review_workflow_publishes_only_after_explicit_authorization():
    workflow = yaml.safe_load((ROOT / ".github/workflows/tiny-dfr-source-publication.yml").read_text())
    assert set(workflow["permissions"].values()) == {"read"}
    assert "permissions" not in workflow["jobs"]["prepare"]
    release = workflow["jobs"]["release"]
    assert release["needs"] == "prepare"
    assert release["if"] == "${{ inputs.publish }}"
    assert release["permissions"] == {"contents": "write"}
    source = SCRIPT.read_text()
    assert "gh release" not in source
    assert "--source-digest" in source
    assert "--signer-workflow" in source
    assert ".conclusion == \"success\"" in source
    assert ".head_repository.full_name == $repo" in source
    assert "packages/tiny-dfr" not in source


def test_review_workflow_actions_match_the_lockfile():
    workflow_path = ".github/workflows/tiny-dfr-source-publication.yml"
    workflow = yaml.safe_load((ROOT / workflow_path).read_text())
    locked_actions = yaml.safe_load((ROOT / ".github/workflows/actions.lock").read_text())[
        "workflows"
    ][workflow_path]
    workflow_actions = {
        step["uses"]
        for job in workflow["jobs"].values()
        for step in job["steps"]
        if "uses" in step
    }

    assert workflow_actions == set(locked_actions)
