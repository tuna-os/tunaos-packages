"""CI source capture trust boundaries, with registry/process boundary fakes."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "scripts/capture-tiny-dfr-inputs-ci.sh"


def capture(tmp_path, *, ci="true", repository="tuna-os/tunaos-packages", host="aarch64",
            child_bad=False, config_bad=False, platform="arm64", duplicate=False):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fixture = tmp_path / "registry"
    fixture.mkdir()
    config = json.dumps({"os": "linux", "architecture": platform}).encode()
    config_digest = "sha256:" + hashlib.sha256(config).hexdigest()
    child = json.dumps({"config": {"digest": config_digest}}).encode()
    child_digest = "sha256:" + hashlib.sha256(child).hexdigest()
    descriptor = {"digest": child_digest, "platform": {"os": "linux", "architecture": "arm64"}}
    (fixture / "index").write_text(json.dumps({"manifests": [descriptor] * (2 if duplicate else 1)}))
    (fixture / "child").write_bytes(child + (b"tampered" if child_bad else b""))
    (fixture / "config").write_bytes(config + (b"tampered" if config_bad else b""))
    log = tmp_path / "calls"
    commands = {
        "uname": f"echo {host}\n",
        "sudo": 'exec "$@"\n',
        "skopeo": (
            f'printf "skopeo %s\\n" "$*" >> {log}\n'
            f'if [[ "$*" == *:latest ]]; then cat {fixture}/index; '
            f'elif [[ "$*" == *--config* ]]; then cat {fixture}/config; '
            f'else cat {fixture}/child; fi\n'
        ),
        "podman": f'printf "podman %s\\n" "$*" >> {log}\nexit 23\n',
    }
    for name, body in commands.items():
        path = bindir / name
        path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body)
        path.chmod(0o755)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", GITHUB_ACTIONS=ci,
               GITHUB_REPOSITORY=repository, GITHUB_SHA="a" * 40,
               GITHUB_RUN_ID="10", GITHUB_RUN_ATTEMPT="2")
    result = subprocess.run(["bash", str(CAPTURE)], cwd=tmp_path, env=env,
                            capture_output=True, text=True)
    return result, log.read_text() if log.exists() else "", child_digest


def test_exact_native_child_and_raw_config_bound_before_native_execution(tmp_path):
    result, calls, digest = capture(tmp_path)
    assert result.returncode == 23, result.stderr
    assert calls.count(":latest") == 1
    assert f"--config --raw docker://registry.opensuse.org/opensuse/tumbleweed@{digest}" in calls
    assert f"registry.opensuse.org/opensuse/tumbleweed@{digest}" in calls.splitlines()[-1]
    assert "--interactive" in calls.splitlines()[-1]
    assert "--platform linux/arm64" in calls.splitlines()[-1]
    assert ":/scripts:ro" in calls.splitlines()[-1]


@pytest.mark.parametrize("options", [
    {"ci": "false"}, {"repository": "fork/tunaos-packages"}, {"host": "x86_64"},
])
def test_wrong_producer_or_runner_refuses_before_registry(tmp_path, options):
    result, calls, _ = capture(tmp_path, **options)
    assert result.returncode != 0
    assert calls == ""


@pytest.mark.parametrize("options", [
    {"child_bad": True}, {"config_bad": True}, {"platform": "amd64"}, {"duplicate": True},
])
def test_registry_identity_failures_never_start_native_container(tmp_path, options):
    result, calls, _ = capture(tmp_path, **options)
    assert result.returncode != 0
    assert "podman " not in calls


def test_locked_source_and_license_capture_remains_nonready():
    source = CAPTURE.read_text()
    assert "COMMIT=6267754535c16bd2c1006b946aa032561d8432b3" in source
    assert "cargo vendor --locked vendor" in source
    assert "cmp Cargo.lock /output/Cargo.lock" in source
    assert "cargo metadata --locked --offline" in source
    assert "pkg-config --atleast-version=2.59 librsvg-2.0" in source
    assert "cp LICENSE LICENSE.material /output/" in source
    assert "'readiness': False" in source
    assert "'cpuCompatibilityVerified': False" in source
    assert "--no-gpg-checks" not in source
    assert "grep -qx 'host: aarch64-unknown-linux-gnu'" in source
    assert "zypper --non-interactive install --no-recommends" in source
    assert "bash /scripts/zypper-refresh-with-retry.sh" in source
    assert "zypper --non-interactive refresh" not in source


def test_pull_requests_register_only_unprivileged_source_tests():
    workflow = yaml.safe_load((ROOT / ".github/workflows/tiny-dfr-source-inputs.yml").read_text())
    triggers = workflow.get("on", workflow.get(True))
    assert "pull_request" in triggers and "workflow_dispatch" in triggers
    unit = workflow["jobs"]["source-boundaries"]
    assert unit["if"] == "github.event_name == 'pull_request'"
    assert "permissions" not in unit
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["capture"]["if"] == "github.event_name == 'workflow_dispatch'"
    assert any("tests/test_tiny_dfr_source_inputs.py" in step.get("run", "") for step in unit["steps"])


def test_native_container_inputs_survive_sudo_environment_filter():
    source = CAPTURE.read_text()
    for name in ("COMMIT", "CHILD", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
        assert '-e "'+name+'=$'+name+'"' in source


def test_source_publication_is_explicit_and_digest_checked_before_release():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/tiny-dfr-source-publication.yml").read_text()
    )
    triggers = workflow.get("on") or workflow.get(True)
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert inputs["producer_run"]["type"] == "string"
    assert inputs["publish"]["type"] == "boolean"
    assert inputs["publish"]["default"] is False

    release = workflow["jobs"]["release"]
    assert release["needs"] == "prepare"
    assert release["if"] == "${{ inputs.publish }}"
    assert release["permissions"] == {"contents": "write"}
    prepare_upload = next(
        step["with"]
        for step in workflow["jobs"]["prepare"]["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
    )
    assert prepare_upload["include-hidden-files"] is True
    release_script = "\n".join(step.get("run", "") for step in release["steps"])
    assert release_script.index("sha256sum") < release_script.index("gh release create")
    assert release_script.index('existing_digest" == "sha256:$EXPECTED_SHA"') < release_script.index(
        "gh release create"
    )
    assert "gh release create" in release_script
    assert "tiny-dfr-vendor-6267754535c16bd2c1006b946aa032561d8432b3" in release_script
    # The digest comes from the archive that prepare verified, not from the inactive recipe.
    assert workflow["jobs"]["prepare"]["outputs"].keys() == {"vendor_sha256"}
    assert "needs.prepare.outputs.vendor_sha256" in str(release["steps"][-1]["env"])
    recipe = yaml.safe_load((ROOT / "packaging/tiny-dfr/package.yaml").read_text())
    assert recipe["sources"][0]["sha256"] not in release_script
    assert "package.yaml" not in release_script


def test_publication_prepare_uses_selected_run_and_authenticates_its_source():
    source = (ROOT / "scripts/prepare-tiny-dfr-publication-ci.sh").read_text()
    assert 'RUN="${PRODUCER_RUN:' in source
    assert 'SHA="$(jq -er .head_sha "$OUT/producer-run.json")"' in source
    assert '--source-digest "$SHA"' in source
    assert "expected['producer']['runId'] = int(sys.argv[2])" in source
    assert "expected['producer']['sourceRevision'] = sys.argv[4]" in source
    assert ".event == \"workflow_dispatch\"" in source
    assert '.path == ".github/workflows/tiny-dfr-source-inputs.yml"' in source
    assert "gh attestation verify" in source
    assert "receipt != expected" in source
    assert "38085707264" not in source
    assert "dd0c94685ca05e6232e8e85bc210713c66768155" not in source


def test_tiny_dfr_operator_steps_wait_for_release_before_build_order():
    doc = (ROOT / "docs/ASAHI-EL10-AARCH64.md").read_text()
    assert "Dispatch `.github/workflows/tiny-dfr-source-inputs.yml`" in doc
    assert "producer_run=<id>" in doc
    assert "publish=true" in doc
    repin = doc.index("re-pin the vendor hash from the published asset")
    assert repin < doc.index("re-add `src/asahi/tiny-dfr` under the")
